"""Typed Python client for the llm-knowledge (OpenViking) MCP server."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .client import MCPHttpClient
from .config import ServerConfig, load_server_config


class LLMKnowledgeClient:
    """High-level wrapper around the llm-knowledge (OpenViking) MCP server tools."""

    def __init__(self, config: ServerConfig) -> None:
        self.mcp = MCPHttpClient(config)

    @classmethod
    def from_env(
        cls,
        *,
        env: Mapping[str, str] | None = None,
        env_file: Path | None = None,
    ) -> "LLMKnowledgeClient":
        return cls(load_server_config("llm-knowledge", env=env, env_file=env_file))

    def __enter__(self) -> "LLMKnowledgeClient":
        self.mcp.initialize()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        self.mcp.close()

    def list_tools(self) -> list[dict[str, Any]]:
        return self.mcp.list_tools()

    def call(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.mcp.call_tool(tool_name, arguments)

    def health(self) -> dict[str, Any]:
        """Check whether the OpenViking server is healthy."""
        return self.mcp.call_tool("health", {})

    def list(
        self,
        *,
        uri: str = "viking://",
        recursive: bool = False,
        offset: int = 0,
        limit: int | None = None,
        sort_by: str | None = None,
        sort_order: str | None = None,
    ) -> dict[str, Any]:
        """List one sorted page under a viking:// directory URI."""
        return self.mcp.call_tool(
            "list",
            {
                "uri": uri,
                "recursive": recursive,
                "offset": offset,
                "limit": limit,
                "sort_by": sort_by,
                "sort_order": sort_order,
            },
        )

    def tree(
        self,
        *,
        uri: str = "viking://",
        level_limit: int = 3,
        include_abstract: bool = False,
        offset: int = 0,
        limit: int | None = None,
        node_limit: int = 1000,
    ) -> dict[str, Any]:
        """Show one visible page from a recursive directory tree."""
        return self.mcp.call_tool(
            "tree",
            {
                "uri": uri,
                "level_limit": level_limit,
                "include_abstract": include_abstract,
                "offset": offset,
                "limit": limit,
                "node_limit": node_limit,
            },
        )

    def read(
        self,
        *,
        uri: str | None = None,
        uris: list[str] | None = None,
        offset: int = 0,
        limit: int = -1,
    ) -> dict[str, Any]:
        """Read one or more viking:// files."""
        if not uri and not uris:
            raise ValueError("Provide either 'uri' or 'uris' to read().")
        return self.mcp.call_tool(
            "read",
            {
                "uri": uri,
                "uris": uris,
                "offset": offset,
                "limit": limit,
            },
        )

    def write(
        self,
        *,
        uri: str,
        content: str,
        mode: str = "replace",
        wait: bool = False,
        resolve_conflicts: bool = False,
        acl: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write text to a viking:// file."""
        return self.mcp.call_tool(
            "write",
            {
                "uri": uri,
                "content": content,
                "mode": mode,
                "wait": wait,
                "resolve_conflicts": resolve_conflicts,
                "acl": acl,
            },
        )

    def edit(
        self,
        *,
        uri: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
        wait: bool = False,
    ) -> dict[str, Any]:
        """Replace an exact string in an existing viking:// file."""
        return self.mcp.call_tool(
            "edit",
            {
                "uri": uri,
                "old_string": old_string,
                "new_string": new_string,
                "replace_all": replace_all,
                "wait": wait,
            },
        )

    def find(
        self,
        *,
        query: str,
        target_uri: str = "",
        context_type: list[str] | None = None,
        level: list[str] | None = None,
        limit: int = 10,
        min_score: float = 0.35,
        read_content: bool = False,
    ) -> dict[str, Any]:
        """Fast semantic retrieval without session context."""
        return self.mcp.call_tool(
            "find",
            {
                "query": query,
                "target_uri": target_uri,
                "context_type": context_type,
                "level": level,
                "limit": limit,
                "min_score": min_score,
                "read_content": read_content,
            },
        )

    def search(
        self,
        *,
        query: str,
        target_uri: str = "",
        context_type: list[str] | None = None,
        limit: int = 10,
        mode: str = "list",
        read_content: bool = False,
        search_type: str = "semantic",
        session_id: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Retrieval with optional session context and intent analysis."""
        args: dict[str, Any] = {
            "query": query,
            "target_uri": target_uri,
            "context_type": context_type,
            "limit": limit,
            "mode": mode,
            "read_content": read_content,
            "search_type": search_type,
            "session_id": session_id,
        }
        if extra:
            args.update(extra)
        return self.mcp.call_tool("search", args)

    def grep(
        self,
        *,
        uri: str,
        pattern: list[str],
        case_insensitive: bool = False,
        node_limit: int = 10,
    ) -> dict[str, Any]:
        """Search content in viking:// files using regex patterns."""
        return self.mcp.call_tool(
            "grep",
            {
                "uri": uri,
                "pattern": pattern,
                "case_insensitive": case_insensitive,
                "node_limit": node_limit,
            },
        )

    def glob(
        self,
        *,
        pattern: str,
        uri: str = "viking://",
        node_limit: int = 100,
    ) -> dict[str, Any]:
        """Find viking:// files matching a glob pattern."""
        return self.mcp.call_tool(
            "glob",
            {
                "pattern": pattern,
                "uri": uri,
                "node_limit": node_limit,
            },
        )

    def remember(self, *, messages: list[dict[str, Any]]) -> dict[str, Any]:
        """Submit messages for long-term memory extraction."""
        return self.mcp.call_tool("remember", {"messages": messages})

    def forget(self, *, uri: str, recursive: bool = False) -> dict[str, Any]:
        """Permanently delete a viking:// URI (irreversible)."""
        return self.mcp.call_tool("forget", {"uri": uri, "recursive": recursive})

    def download(self, *, uri: str) -> dict[str, Any]:
        """Get a short-lived download URL for a single viking:// file."""
        return self.mcp.call_tool("download", {"uri": uri})

    def add_resource(self, **kwargs: Any) -> dict[str, Any]:
        """Add a resource to OpenViking (asynchronous)."""
        return self.mcp.call_tool("add_resource", kwargs)

    def add_skill(self, **kwargs: Any) -> dict[str, Any]:
        """Create, install, or replace an agent skill in OpenViking."""
        return self.mcp.call_tool("add_skill", kwargs)

    def list_watches(self) -> dict[str, Any]:
        return self.mcp.call_tool("list_watches", {})

    def cancel_watch(self, *, to_uri: str) -> dict[str, Any]:
        return self.mcp.call_tool("cancel_watch", {"to_uri": to_uri})

    def get_acl(self, *, uri: str) -> dict[str, Any]:
        return self.mcp.call_tool("get_acl", {"uri": uri})

    def set_acl(self, *, uri: str, acl: dict[str, Any]) -> dict[str, Any]:
        return self.mcp.call_tool("set_acl", {"uri": uri, "acl": acl})

    def list_users(
        self,
        *,
        query: str | None = None,
        limit: int | None = None,
        page: int | None = None,
        include_credentials: bool | None = None,
    ) -> dict[str, Any]:
        return self.mcp.call_tool(
            "list_users",
            {
                "query": query,
                "limit": limit,
                "page": page,
                "include_credentials": include_credentials,
            },
        )

    def list_groups(self) -> dict[str, Any]:
        return self.mcp.call_tool("list_groups", {})

    def rule_search(
        self,
        *,
        task_context: str,
        rule_probability_threshold: float | None = None,
    ) -> dict[str, Any]:
        return self.mcp.call_tool(
            "rule_search",
            {
                "task_context": task_context,
                "rule_probability_threshold": rule_probability_threshold,
            },
        )

    def privacy_tree(self, *, category: str | None = None) -> dict[str, Any]:
        return self.mcp.call_tool("privacy_tree", {"category": category})

    def privacy_resolve(self, *, reference: str) -> dict[str, Any]:
        return self.mcp.call_tool("privacy_resolve", {"reference": reference})

    def privacy_upsert(
        self,
        *,
        category: str,
        target_key: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        return self.mcp.call_tool(
            "privacy_upsert",
            {"category": category, "target_key": target_key, "values": values},
        )

    def find_mcp_tools(self, *, query: str, limit: int | None = None) -> dict[str, Any]:
        return self.mcp.call_tool("find_mcp_tools", {"query": query, "limit": limit})

    def invoke_mcp_tool(
        self,
        *,
        tool_uri: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.mcp.call_tool(
            "invoke_mcp_tool",
            {"tool_uri": tool_uri, "arguments": arguments},
        )
