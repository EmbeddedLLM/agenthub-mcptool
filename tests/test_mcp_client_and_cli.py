"""Integration tests using a local mock MCP Streamable HTTP server."""

from __future__ import annotations

import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

from agenthub_mcptool import (
    AgentKanbanClient,
    LLMKnowledgeClient,
    MCPHttpClient,
    MCPToolError,
    MCPTransportError,
    ServerConfig,
)
from agenthub_mcptool.cli import main, main_kanban, main_knowledge

REPO_ROOT = Path(__file__).resolve().parents[1]


class _MockMCPState:
    def __init__(self, expected_token: str, *, sse_mode: bool = False) -> None:
        self.expected_token = expected_token
        self.sse_mode = sse_mode
        self.session_id = "sess-mock-12345"
        self.calls: list[dict[str, Any]] = []
        self.deleted_sessions: list[str] = []


def _make_handler(state: _MockMCPState) -> type[http.server.BaseHTTPRequestHandler]:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _check_auth(self) -> bool:
            auth = self.headers.get("Authorization", "")
            if auth != f"Bearer {state.expected_token}":
                # Intentionally echo the received Authorization header to test client redaction!
                body = f"Unauthorized header received: {auth}".encode("utf-8")
                self.send_response(401)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return False
            return True

        def do_DELETE(self) -> None:
            if not self._check_auth():
                return
            sid = self.headers.get("Mcp-Session-Id", "")
            state.deleted_sessions.append(sid)
            self.send_response(204)
            self.end_headers()

        def do_POST(self) -> None:
            if not self._check_auth():
                return
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            method = payload.get("method")
            req_id = payload.get("id")
            params = payload.get("params") or {}
            state.calls.append(
                {
                    "method": method,
                    "params": params,
                    "session_id": self.headers.get("Mcp-Session-Id"),
                }
            )

            if method == "notifications/initialized":
                self.send_response(202)
                self.end_headers()
                return

            if method == "initialize":
                result: dict[str, Any] = {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "mock-mcp", "version": "1.0.0"},
                }
            elif method == "tools/list":
                result = {
                    "tools": [
                        {"name": "list_statuses", "description": "List columns"},
                        {"name": "list", "description": "List viking dir"},
                    ]
                }
            elif method == "tools/call":
                tool = params.get("name")
                arguments = params.get("arguments", {})
                if tool == "fail_with_secret":
                    result = {
                        "isError": True,
                        "content": [
                            {
                                "type": "text",
                                "text": f"Boom with leaked token {state.expected_token}",
                            }
                        ],
                    }
                else:
                    result = {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps({"tool": tool, "arguments": arguments}),
                            }
                        ]
                    }
            else:
                self._send_json({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}})
                return

            rpc_resp = {"jsonrpc": "2.0", "id": req_id, "result": result}
            if state.sse_mode and method == "tools/call":
                self._send_sse(rpc_resp)
            else:
                self._send_json(rpc_resp, include_session=(method == "initialize"))

        def _send_json(self, obj: dict[str, Any], *, include_session: bool = False) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            if include_session:
                self.send_header("Mcp-Session-Id", state.session_id)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_sse(self, obj: dict[str, Any]) -> None:
            notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 50}})
            final = json.dumps(obj)
            body = f"event: message\ndata: {notif}\n\nevent: message\ndata: {final}\n\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


class TestMCPBridgeEndToEnd(unittest.TestCase):
    def _start_server(self, token: str = "secret-test-key-abcdef", *, sse_mode: bool = False):
        state = _MockMCPState(token, sse_mode=sse_mode)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(state))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/mcp"
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        return url, state

    def test_json_and_session_lifecycle(self) -> None:
        token = "secret-test-key-abcdef"
        url, state = self._start_server(token, sse_mode=False)
        cfg = ServerConfig(name="agentkanban", url=url, api_key=token)

        with AgentKanbanClient(cfg) as kanban:
            statuses = kanban.list_statuses()
            created = kanban.create_issue(title="Fix bug", status_id="col-1", description="Details")

        self.assertIn("list_statuses", statuses["content"][0]["text"])
        self.assertIn("Fix bug", created["content"][0]["text"])
        # Verify Mcp-Session-Id was propagated after initialize and closed via DELETE.
        tool_calls = [c for c in state.calls if c["method"] == "tools/call"]
        self.assertEqual(len(tool_calls), 2)
        self.assertTrue(all(c["session_id"] == state.session_id for c in tool_calls))
        self.assertEqual(state.deleted_sessions, [state.session_id])

    def test_sse_response_parsing(self) -> None:
        token = "secret-sse-key-123456"
        url, _state = self._start_server(token, sse_mode=True)
        cfg = ServerConfig(name="llm-knowledge", url=url, api_key=token)

        with LLMKnowledgeClient(cfg) as kb:
            res = kb.list(uri="viking://resources", recursive=True)
        payload = json.loads(res["content"][0]["text"])
        self.assertEqual(payload["tool"], "list")
        self.assertEqual(payload["arguments"]["uri"], "viking://resources")
        self.assertTrue(payload["arguments"]["recursive"])

    def test_http_401_and_tool_errors_redact_api_key(self) -> None:
        real_token = "server-expected-secret-999"
        wrong_token = "wrong-client-secret-777"
        url, _state = self._start_server(real_token)

        bad_cfg = ServerConfig(name="agentkanban", url=url, api_key=wrong_token)
        with self.assertRaises(MCPTransportError) as ctx:
            with MCPHttpClient(bad_cfg) as client:
                client.list_tools()
        self.assertNotIn(wrong_token, str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))

        good_cfg = ServerConfig(name="agentkanban", url=url, api_key=real_token)
        with self.assertRaises(MCPToolError) as tctx:
            with MCPHttpClient(good_cfg) as client:
                client.call_tool("fail_with_secret", {})
        self.assertNotIn(real_token, str(tctx.exception))
        self.assertIn("[REDACTED]", str(tctx.exception))

    def test_cli_commands_and_forget_guard(self) -> None:
        token = "cli-secret-token-424242"
        url, _state = self._start_server(token)

        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "secrets.env"
            env_file.write_text(
                f"AGENTKANBAN_MCP_URL={url}\n"
                f"AGENTKANBAN_API_KEY={token}\n"
                f"LLM_KNOWLEDGE_MCP_URL={url}\n"
                f"LLM_KNOWLEDGE_API_KEY={token}\n",
                encoding="utf-8",
            )
            os.chmod(env_file, 0o600)

            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(["--env-file", str(env_file), "doctor"])
            self.assertEqual(rc, 0)
            self.assertIn("connectivity: OK", out.getvalue())
            self.assertNotIn(token, out.getvalue())

            # Test alias entrypoint with trailing --raw flag.
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main_kanban(["--env-file", str(env_file), "statuses", "--raw"])
            self.assertEqual(rc, 0)
            parsed = json.loads(out.getvalue())
            self.assertIn("content", parsed)

            # Test forget safety guard (refused without --confirm-delete).
            err = io.StringIO()
            with redirect_stderr(err):
                rc = main_knowledge(["--env-file", str(env_file), "forget", "--uri", "viking://user/tmp.md"])
            self.assertEqual(rc, 2)
            self.assertIn("--confirm-delete", err.getvalue())

            # Test forget succeeds with --confirm-delete.
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main_knowledge(
                    [
                        "--env-file",
                        str(env_file),
                        "forget",
                        "--uri",
                        "viking://user/tmp.md",
                        "--confirm-delete",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertIn("viking://user/tmp.md", out.getvalue())

    def test_install_skills_and_skill_scripts(self) -> None:
        token = "skill-script-secret-5555"
        url, _state = self._start_server(token)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "installed-skills"
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(["install-skills", "--target", str(target)])
            self.assertEqual(rc, 0)
            for skill in ("agentkanban", "llm-knowledge"):
                skill_md = target / skill / "SKILL.md"
                self.assertTrue(skill_md.is_file())
                text = skill_md.read_text(encoding="utf-8")
                self.assertTrue(text.startswith("---\nname: " + skill))
                self.assertIn("Security Rules", text)

            # Run the installed skill script against the mock server using AGENTHUB_MCPTOOL_REPO.
            script = target / "agentkanban" / "scripts" / "kanban.py"
            env = dict(os.environ)
            env.pop("PYTHONPATH", None)
            env["AGENTHUB_MCPTOOL_REPO"] = str(REPO_ROOT)
            env["AGENTKANBAN_MCP_URL"] = url
            env["AGENTKANBAN_API_KEY"] = token
            proc = subprocess.run(
                [sys.executable, str(script), "identity"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("get_identity", proc.stdout)
            self.assertNotIn(token, proc.stdout)

    def test_all_skill_frontmatter_valid_single_line(self) -> None:
        skill_files = [
            REPO_ROOT / "SKILL.md",
            REPO_ROOT / "skills" / "agentkanban" / "SKILL.md",
            REPO_ROOT / "skills" / "llm-knowledge" / "SKILL.md",
        ]
        for skill_md in skill_files:
            self.assertTrue(skill_md.is_file(), f"Missing {skill_md}")
            lines = skill_md.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "---", f"{skill_md} must start with YAML frontmatter")
            end = lines.index("---", 1)
            fm = {}
            for line in lines[1:end]:
                key, _, val = line.partition(":")
                fm[key.strip()] = val.strip().strip('"').strip("'")
            self.assertTrue(fm.get("name"), f"{skill_md} missing non-empty name")
            self.assertTrue(fm.get("description"), f"{skill_md} missing non-empty description")
            self.assertFalse(fm["description"].startswith((">", "|")), f"{skill_md} should use single-line description")


if __name__ == "__main__":
    unittest.main()
