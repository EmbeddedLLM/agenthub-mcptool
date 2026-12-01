"""Unit tests for configuration loading and API key hygiene."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from agenthub_mcptool.config import (
    DEFAULT_SERVER_URLS,
    ConfigError,
    load_server_config,
    parse_env_file,
    redact_secrets,
)


class TestConfigAndSecurity(unittest.TestCase):
    def test_default_server_urls_used_when_url_omitted(self) -> None:
        cfg_k = load_server_config(
            "agentkanban",
            env={"AGENTKANBAN_API_KEY": "sk-kanban-default-url-test"},
            env_file=Path("/nonexistent"),
        )
        cfg_l = load_server_config(
            "llm-knowledge",
            env={"LLM_KNOWLEDGE_API_KEY": "sk-knowledge-default-url-test"},
            env_file=Path("/nonexistent"),
        )
        self.assertEqual(cfg_k.url, DEFAULT_SERVER_URLS["agentkanban"])
        self.assertEqual(cfg_l.url, DEFAULT_SERVER_URLS["llm-knowledge"])

    def test_load_from_env_and_masking(self) -> None:
        secret = "sk-test-super-secret-value-987654"
        env = {
            "AGENTKANBAN_MCP_URL": "https://kanban.example.com/mcp",
            "AGENTKANBAN_API_KEY": secret,
        }
        cfg = load_server_config("agentkanban", env=env, env_file=Path("/nonexistent"))
        self.assertEqual(cfg.name, "agentkanban")
        self.assertEqual(cfg.build_auth_headers(), {"Authorization": f"Bearer {secret}"})
        self.assertNotIn(secret, repr(cfg))
        summary = cfg.masked_summary()
        self.assertNotIn(secret, str(summary))
        self.assertIn("redacted", str(summary["api_key"]))

    def test_custom_auth_header_without_scheme(self) -> None:
        env = {
            "LLM_KNOWLEDGE_MCP_URL": "https://viking.example.com/mcp",
            "LLM_KNOWLEDGE_API_KEY": "ovk-raw-key-12345",
            "LLM_KNOWLEDGE_AUTH_HEADER": "X-API-Key",
        }
        cfg = load_server_config("knowledge", env=env, env_file=Path("/nonexistent"))
        self.assertEqual(cfg.name, "llm-knowledge")
        self.assertEqual(cfg.build_auth_headers(), {"X-API-Key": "ovk-raw-key-12345"})

    def test_placeholder_key_rejected(self) -> None:
        env = {
            "AGENTKANBAN_MCP_URL": "https://kanban.example.com/mcp",
            "AGENTKANBAN_API_KEY": "YOUR_AGENTKANBAN_API_KEY_HERE",
        }
        with self.assertRaises(ConfigError):
            load_server_config("agentkanban", env=env, env_file=Path("/nonexistent"))

    def test_env_precedence_and_permission_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            local_env = tmp_path / ".env"
            local_env.write_text(
                "AGENTKANBAN_MCP_URL=https://local.example.com/mcp\n"
                "AGENTKANBAN_API_KEY=local-secret-1111\n",
                encoding="utf-8",
            )
            os.chmod(local_env, 0o644)

            secrets_env = tmp_path / "secrets.env"
            secrets_env.write_text(
                "AGENTKANBAN_MCP_URL=https://private.example.com/mcp\n"
                "AGENTKANBAN_API_KEY=private-secret-2222\n",
                encoding="utf-8",
            )
            os.chmod(secrets_env, 0o600)

            buf = io.StringIO()
            with redirect_stderr(buf):
                cfg = load_server_config(
                    "agentkanban",
                    env={"AGENTKANBAN_API_KEY": "override-secret-3333"},
                    env_file=secrets_env,
                    cwd=tmp_path,
                )
            self.assertEqual(cfg.url, "https://private.example.com/mcp")
            self.assertEqual(cfg.api_key, "override-secret-3333")
            if os.name == "posix":
                self.assertIn("chmod 600", buf.getvalue())

    def test_parse_env_file_quiet_when_0600(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "secrets.env"
            path.write_text("export FOO='bar'\n# comment\nBAZ=\"qux\"\n", encoding="utf-8")
            os.chmod(path, 0o600)
            buf = io.StringIO()
            with redirect_stderr(buf):
                parsed = parse_env_file(path)
            self.assertEqual(parsed, {"FOO": "bar", "BAZ": "qux"})
            self.assertEqual(buf.getvalue(), "")

    def test_redact_secrets(self) -> None:
        secret = "tok_live_abc123xyz789"
        raw = f"Failed auth with Authorization: Bearer {secret} and raw={secret}"
        scrubbed = redact_secrets(raw, [secret])
        self.assertNotIn(secret, scrubbed)
        self.assertIn("[REDACTED]", scrubbed)


if __name__ == "__main__":
    unittest.main()
