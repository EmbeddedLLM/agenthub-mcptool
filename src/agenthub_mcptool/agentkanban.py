"""Typed Python client for the agentkanban MCP server."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .client import MCPHttpClient
from .config import ServerConfig, load_server_config


class AgentKanbanClient:
    """High-level wrapper around the agentkanban MCP server tools."""

    def __init__(self, config: ServerConfig) -> None:
        self.mcp = MCPHttpClient(config)

    @classmethod
    def from_env(
        cls,
        *,
        env: Mapping[str, str] | None = None,
        env_file: Path | None = None,
    ) -> "AgentKanbanClient":
        return cls(load_server_config("agentkanban", env=env, env_file=env_file))

    def __enter__(self) -> "AgentKanbanClient":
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

    def get_identity(self) -> dict[str, Any]:
        """Return the authenticated team member ID and accessible project."""
        return self.mcp.call_tool("get_identity", {})

    def list_statuses(self) -> dict[str, Any]:
        """List the Kanban columns for the authenticated project."""
        return self.mcp.call_tool("list_statuses", {})

    def list_issues(
        self,
        *,
        status_id: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> dict[str, Any]:
        """List or search issues in the authenticated project."""
        return self.mcp.call_tool(
            "list_issues",
            {
                "status_id": status_id,
                "search": search,
                "limit": limit,
                "offset": offset,
            },
        )

    def create_issue(
        self,
        *,
        title: str,
        status_id: str,
        description: str | None = None,
    ) -> dict[str, Any]:
        """Create an issue in the authenticated project."""
        return self.mcp.call_tool(
            "create_issue",
            {
                "title": title,
                "status_id": status_id,
                "description": description,
            },
        )

    def move_issue(self, *, issue_id: str, status_id: str) -> dict[str, Any]:
        """Move an issue to a different Kanban column."""
        return self.mcp.call_tool(
            "move_issue",
            {
                "issue_id": issue_id,
                "status_id": status_id,
            },
        )

    def assign_issue(
        self,
        *,
        issue_id: str,
        assignee_user_id: str | None = None,
    ) -> dict[str, Any]:
        """Assign an issue to an organization member (or self if omitted)."""
        return self.mcp.call_tool(
            "assign_issue",
            {
                "issue_id": issue_id,
                "assignee_user_id": assignee_user_id,
            },
        )

    def add_comment(self, *, issue_id: str, message: str) -> dict[str, Any]:
        """Post a handoff comment as the authenticated member."""
        return self.mcp.call_tool(
            "add_comment",
            {
                "issue_id": issue_id,
                "message": message,
            },
        )
