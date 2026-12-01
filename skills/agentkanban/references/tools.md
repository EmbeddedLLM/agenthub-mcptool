# AgentKanban MCP Tool Reference

All tools operate on the project scoped to the user's `AGENTKANBAN_API_KEY`.

| MCP Tool | CLI Shortcut | Required Arguments | Optional Arguments | Description |
| :--- | :--- | :--- | :--- | :--- |
| `get_identity` | `kanban identity` | *(none)* | *(none)* | Return authenticated team member ID and accessible project |
| `list_statuses` | `kanban statuses` | *(none)* | *(none)* | List Kanban columns (`status_id` UUIDs) |
| `list_issues` | `kanban issues` | *(none)* | `status_id` (uuid), `search` (string), `limit` (int), `offset` (int) | List or search issues |
| `create_issue` | `kanban create` | `title` (string), `status_id` (uuid) | `description` (string) | Create a new issue |
| `move_issue` | `kanban move` | `issue_id` (uuid), `status_id` (uuid) | *(none)* | Move an issue to a different column |
| `assign_issue` | `kanban assign` | `issue_id` (uuid) | `assignee_user_id` (uuid; omit for self) | Add an org member as assignee |
| `add_comment` | `kanban comment` | `issue_id` (uuid), `message` (string) | *(none)* | Post a handoff comment |

## Dynamic Discovery & Raw Calls

If the server adds new tools, inspect and call them dynamically:

```bash
agenthub-mcptool tools agentkanban
agenthub-mcptool call agentkanban list_issues --json '{"limit": 5}'
```
