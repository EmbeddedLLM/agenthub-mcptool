"""Configuration loading and API key hygiene helpers."""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

DEFAULT_ENV_FILE = Path.home() / ".config" / "agenthub-mcptool" / "secrets.env"
DEFAULT_TIMEOUT = 60.0

SERVER_PREFIXES: dict[str, str] = {
    "agentkanban": "AGENTKANBAN",
    "llm-knowledge": "LLM_KNOWLEDGE",
}

_PLACEHOLDER_PATTERNS = (
    "YOUR_AGENTKANBAN_API_KEY_HERE",
    "YOUR_LLM_KNOWLEDGE_API_KEY_HERE",
    "REPLACE_ME",
    "CHANGEME",
)

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE)


class ConfigError(ValueError):
    """Raised when server configuration is missing or invalid."""


@dataclass(frozen=True)
class ServerConfig:
    """Connection and authentication settings for a single MCP server."""

    name: str
    url: str
    api_key: str = field(repr=False)
    auth_header: str = "Authorization"
    auth_scheme: str = "Bearer"
    extra_headers: dict[str, str] = field(default_factory=dict, repr=False)
    timeout: float = DEFAULT_TIMEOUT

    def build_auth_headers(self) -> dict[str, str]:
        """Return HTTP headers including authentication and any extra headers."""
        headers: dict[str, str] = dict(self.extra_headers)
        if self.api_key:
            value = f"{self.auth_scheme} {self.api_key}".strip() if self.auth_scheme else self.api_key
            headers[self.auth_header] = value
        return headers

    def secrets_to_redact(self) -> list[str]:
        """Return sensitive strings that must never appear in logs or errors."""
        secrets: list[str] = []
        if self.api_key:
            secrets.append(self.api_key)
        for key, val in self.extra_headers.items():
            lower = key.lower()
            if val and any(tok in lower for tok in ("auth", "key", "token", "secret")):
                secrets.append(val)
        return secrets

    def masked_summary(self) -> dict[str, object]:
        """Return a safe, non-secret summary suitable for diagnostics."""
        return {
            "server": self.name,
            "url": self.url,
            "auth_header": self.auth_header,
            "auth_scheme": self.auth_scheme or "(raw)",
            "api_key": f"set (len={len(self.api_key)}, redacted)" if self.api_key else "NOT SET",
            "extra_header_keys": sorted(self.extra_headers.keys()),
            "timeout": self.timeout,
        }


def redact_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """Scrub known API keys and Bearer tokens from error messages or logs."""
    result = text
    for secret in sorted({s for s in secrets if s}, key=len, reverse=True):
        result = result.replace(secret, "[REDACTED]")
    result = _BEARER_RE.sub(r"\1[REDACTED]", result)
    return result


def warn_if_insecure_permissions(path: Path) -> None:
    """Warn on stderr if a secrets file is readable by group or others."""
    if os.name != "posix":
        return
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return
    if mode & 0o077:
        print(
            f"[security warning] {path} has permissions {oct(mode)}; "
            f"restrict it with: chmod 600 {path}",
            file=sys.stderr,
        )


def parse_env_file(path: Path, *, check_permissions: bool = True) -> dict[str, str]:
    """Parse a dotenv-style file without mutating os.environ."""
    if not path.is_file():
        return {}
    if check_permissions:
        warn_if_insecure_permissions(path)
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def resolve_env_values(
    env: Mapping[str, str] | None = None,
    *,
    env_file: Path | None = None,
    cwd: Path | None = None,
) -> dict[str, str]:
    """Merge local .env, user secrets.env, and process environment (highest priority)."""
    base_env = dict(os.environ if env is None else env)
    merged: dict[str, str] = {}

    local_dotenv = (cwd or Path.cwd()) / ".env"
    if local_dotenv.is_file():
        merged.update(parse_env_file(local_dotenv, check_permissions=True))

    configured_file = env_file
    if configured_file is None:
        env_file_str = base_env.get("AGENTHUB_MCPTOOL_ENV_FILE")
        configured_file = Path(env_file_str).expanduser() if env_file_str else DEFAULT_ENV_FILE
    if configured_file.is_file():
        merged.update(parse_env_file(configured_file, check_permissions=True))

    merged.update(base_env)
    return merged


def normalize_server_name(server: str) -> str:
    """Normalize aliases to canonical server names."""
    key = server.strip().lower().replace("_", "-")
    aliases = {
        "kanban": "agentkanban",
        "agentkanban": "agentkanban",
        "knowledge": "llm-knowledge",
        "openviking": "llm-knowledge",
        "llm-knowledge": "llm-knowledge",
    }
    if key not in aliases:
        raise ConfigError(
            f"Unknown MCP server '{server}'. Expected one of: {', '.join(sorted(SERVER_PREFIXES))}."
        )
    return aliases[key]


def load_server_config(
    server: str,
    *,
    env: Mapping[str, str] | None = None,
    env_file: Path | None = None,
    cwd: Path | None = None,
    require_api_key: bool = True,
) -> ServerConfig:
    """Load validated MCP server settings from env vars and user-private env files."""
    canonical = normalize_server_name(server)
    prefix = SERVER_PREFIXES[canonical]
    values = resolve_env_values(env=env, env_file=env_file, cwd=cwd)

    url = values.get(f"{prefix}_MCP_URL", "").strip()
    if not url:
        raise ConfigError(
            f"Missing {prefix}_MCP_URL for '{canonical}'. "
            f"Set it in your environment or run 'agenthub-mcptool init' to configure {DEFAULT_ENV_FILE}."
        )
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ConfigError(
            f"Invalid {prefix}_MCP_URL '{url}': must start with http:// or https://."
        )

    api_key = values.get(f"{prefix}_API_KEY", "").strip()
    if require_api_key:
        if not api_key or any(p in api_key for p in _PLACEHOLDER_PATTERNS):
            raise ConfigError(
                f"Missing or placeholder {prefix}_API_KEY for '{canonical}'. "
                f"Provide your own API key via environment variable or {DEFAULT_ENV_FILE} "
                f"(never paste keys into an AI agent chat prompt)."
            )

    auth_header = values.get(f"{prefix}_AUTH_HEADER", "Authorization").strip() or "Authorization"
    if f"{prefix}_AUTH_SCHEME" in values:
        auth_scheme = values[f"{prefix}_AUTH_SCHEME"].strip()
    else:
        auth_scheme = "Bearer" if auth_header.lower() == "authorization" else ""

    extra_headers_raw = values.get(f"{prefix}_EXTRA_HEADERS", "").strip()
    extra_headers: dict[str, str] = {}
    if extra_headers_raw:
        try:
            parsed = json.loads(extra_headers_raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Invalid JSON in {prefix}_EXTRA_HEADERS: {exc}") from exc
        if not isinstance(parsed, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
        ):
            raise ConfigError(f"{prefix}_EXTRA_HEADERS must be a JSON object of string key/values.")
        extra_headers = parsed

    timeout_raw = values.get("AGENTHUB_MCPTOOL_TIMEOUT", "").strip()
    timeout = DEFAULT_TIMEOUT
    if timeout_raw:
        try:
            timeout = float(timeout_raw)
            if timeout <= 0:
                raise ValueError("must be > 0")
        except ValueError as exc:
            raise ConfigError(f"Invalid AGENTHUB_MCPTOOL_TIMEOUT '{timeout_raw}': {exc}") from exc

    return ServerConfig(
        name=canonical,
        url=url,
        api_key=api_key,
        auth_header=auth_header,
        auth_scheme=auth_scheme,
        extra_headers=extra_headers,
        timeout=timeout,
    )
