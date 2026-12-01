"""Zero-dependency MCP Streamable HTTP (JSON-RPC 2.0) client."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .config import ServerConfig, redact_secrets

PROTOCOL_VERSION = "2025-03-26"
CLIENT_INFO = {"name": "agenthub-mcptool", "version": "0.1.0"}


class MCPError(RuntimeError):
    """Base error for MCP client failures."""


class MCPTransportError(MCPError):
    """Raised when an HTTP/network error occurs talking to the MCP server."""


class MCPProtocolError(MCPError):
    """Raised when the MCP server returns malformed or JSON-RPC error responses."""

    def __init__(self, message: str, *, code: int | None = None, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


class MCPToolError(MCPError):
    """Raised when a tool call completes with isError=true."""

    def __init__(self, tool_name: str, message: str, *, raw: dict[str, Any] | None = None) -> None:
        super().__init__(f"Tool '{tool_name}' failed: {message}")
        self.tool_name = tool_name
        self.raw = raw


def _parse_sse_messages(body: str) -> list[dict[str, Any]]:
    """Extract JSON-RPC payloads from a text/event-stream (SSE) body."""
    messages: list[dict[str, Any]] = []
    data_lines: list[str] = []

    def flush() -> None:
        if not data_lines:
            return
        payload = "\n".join(data_lines).strip()
        data_lines.clear()
        if not payload or payload == "[DONE]":
            return
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError:
            return
        if isinstance(obj, dict):
            messages.append(obj)
        elif isinstance(obj, list):
            messages.extend(item for item in obj if isinstance(item, dict))

    for line in body.splitlines():
        if line == "":
            flush()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip(" "))
    flush()
    return messages


def extract_tool_text(result: dict[str, Any]) -> str:
    """Extract human-readable text from an MCP tools/call result."""
    content = result.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                parts.append(str(block))
                continue
            btype = block.get("type")
            if btype == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
            elif btype == "resource" and isinstance(block.get("resource"), dict):
                res = block["resource"]
                if "text" in res:
                    parts.append(str(res["text"]))
                else:
                    parts.append(json.dumps(res, indent=2))
            else:
                parts.append(json.dumps(block, indent=2))
        if parts:
            return "\n".join(parts)
    if "structuredContent" in result:
        return json.dumps(result["structuredContent"], indent=2)
    return json.dumps(result, indent=2)


class MCPHttpClient:
    """Stateful MCP Streamable HTTP client using Python's standard library."""

    def __init__(self, config: ServerConfig) -> None:
        self.config = config
        self._session_id: str | None = None
        self._initialized: bool = False
        self._next_id: int = 1
        self.server_info: dict[str, Any] = {}
        self.server_capabilities: dict[str, Any] = {}

    def __enter__(self) -> "MCPHttpClient":
        self.initialize()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _redact(self, text: str) -> str:
        return redact_secrets(text, self.config.secrets_to_redact())

    def _build_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        headers.update(self.config.build_auth_headers())
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _post_jsonrpc(
        self,
        payload: dict[str, Any],
        *,
        expect_response: bool = True,
    ) -> dict[str, Any] | None:
        raw_body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.config.url,
            data=raw_body,
            headers=self._build_headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                session_id = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if session_id:
                    self._session_id = session_id
                status = resp.status
                content_type = (resp.headers.get("Content-Type") or "").lower()
                body_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            safe_detail = self._redact(err_body.strip()[:500])
            raise MCPTransportError(
                f"HTTP {exc.code} from {self.config.name} ({self.config.url})"
                + (f": {safe_detail}" if safe_detail else "")
            ) from None
        except urllib.error.URLError as exc:
            safe_reason = self._redact(str(exc.reason))
            raise MCPTransportError(
                f"Network error connecting to {self.config.name} ({self.config.url}): {safe_reason}"
            ) from None
        except TimeoutError:
            raise MCPTransportError(
                f"Request to {self.config.name} timed out after {self.config.timeout}s"
            ) from None

        if not expect_response or status in (202, 204) or not body_bytes.strip():
            return None

        text = body_bytes.decode("utf-8", errors="replace")
        req_id = payload.get("id")

        if "text/event-stream" in content_type or text.lstrip().startswith(("event:", "data:")):
            messages = _parse_sse_messages(text)
            if not messages:
                raise MCPProtocolError(
                    f"Empty SSE response from {self.config.name}: {self._redact(text[:300])}"
                )
            for msg in messages:
                if req_id is not None and msg.get("id") == req_id:
                    return msg
            return messages[-1]

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MCPProtocolError(
                f"Non-JSON response from {self.config.name}: {self._redact(text[:300])}"
            ) from exc

        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict) and req_id is not None and item.get("id") == req_id:
                    return item
            if parsed and isinstance(parsed[-1], dict):
                return parsed[-1]
        if not isinstance(parsed, dict):
            raise MCPProtocolError(f"Unexpected JSON-RPC payload type: {type(parsed).__name__}")
        return parsed

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        response = self._post_jsonrpc(payload, expect_response=True)
        if response is None:
            raise MCPProtocolError(f"Server {self.config.name} returned an empty response to '{method}'")
        if "error" in response and response["error"] is not None:
            err = response["error"]
            msg = self._redact(str(err.get("message", err)))
            raise MCPProtocolError(
                f"JSON-RPC error from {self.config.name} on '{method}': {msg}",
                code=err.get("code") if isinstance(err, dict) else None,
                data=err.get("data") if isinstance(err, dict) else None,
            )
        result = response.get("result")
        if not isinstance(result, dict):
            return {"value": result}
        return result

    def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._post_jsonrpc(payload, expect_response=False)

    def initialize(self) -> dict[str, Any]:
        """Perform the MCP initialize handshake."""
        result = self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": CLIENT_INFO,
            },
        )
        self.server_info = result.get("serverInfo", {})
        self.server_capabilities = result.get("capabilities", {})
        self._initialized = True
        try:
            self._notify("notifications/initialized")
        except MCPTransportError:
            # Some stateless servers don't require or accept the initialized notification.
            pass
        return result

    def ensure_initialized(self) -> None:
        if not self._initialized:
            self.initialize()

    def close(self) -> None:
        """Best-effort session termination via HTTP DELETE per MCP Streamable HTTP spec."""
        if not self._session_id:
            return
        req = urllib.request.Request(
            self.config.url,
            headers=self._build_headers(),
            method="DELETE",
        )
        try:
            with urllib.request.urlopen(req, timeout=min(self.config.timeout, 10.0)):
                pass
        except Exception:
            pass
        finally:
            self._session_id = None
            self._initialized = False

    def list_tools(self) -> list[dict[str, Any]]:
        """List all tools advertised by the MCP server."""
        self.ensure_initialized()
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {"cursor": cursor} if cursor else {}
            result = self._request("tools/list", params)
            page = result.get("tools", [])
            if isinstance(page, list):
                tools.extend(page)
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        raise_on_tool_error: bool = True,
    ) -> dict[str, Any]:
        """Invoke a named MCP tool and return the raw MCP result dict."""
        self.ensure_initialized()
        clean_args = {k: v for k, v in (arguments or {}).items() if v is not None}
        result = self._request("tools/call", {"name": name, "arguments": clean_args})
        if raise_on_tool_error and result.get("isError"):
            msg = self._redact(extract_tool_text(result))
            raise MCPToolError(name, msg, raw=result)
        return result

    def list_resources(self) -> list[dict[str, Any]]:
        """List MCP resources if supported by the server."""
        self.ensure_initialized()
        result = self._request("resources/list", {})
        resources = result.get("resources", [])
        return resources if isinstance(resources, list) else []

    def read_resource(self, uri: str) -> dict[str, Any]:
        """Read a single MCP resource URI."""
        self.ensure_initialized()
        return self._request("resources/read", {"uri": uri})
