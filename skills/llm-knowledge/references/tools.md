# LLM-Knowledge (OpenViking) MCP Tool Reference

All tools can be invoked through typed CLI shortcuts (`agenthub-mcptool knowledge ...`),
the Python `LLMKnowledgeClient`, or dynamically via:

```bash
agenthub-mcptool call llm-knowledge <tool_name> --json '{...}'
```

## Navigation & File Operations

| Tool | Required Args | Key Optional Args | Purpose |
| :--- | :--- | :--- | :--- |
| `health` | *(none)* | *(none)* | Check OpenViking server health |
| `list` | *(none)* | `uri` (`viking://`), `recursive`, `offset`, `limit`, `sort_by`, `sort_order` | List one sorted directory page |
| `tree` | *(none)* | `uri` (`viking://`), `level_limit` (3), `include_abstract`, `offset`, `limit`, `node_limit` | Recursive directory tree view |
| `read` | `uri` or `uris` | `offset` (0), `limit` (-1) | Read one or several `viking://` files |
| `write` | `uri`, `content` | `mode` (`replace`/`append`), `wait`, `resolve_conflicts`, `acl` | Author or update text files |
| `edit` | `uri`, `old_string`, `new_string` | `replace_all`, `wait` | Exact string replacement |
| `download` | `uri` | *(none)* | Get a short-lived (~10m) single-use download URL for original bytes |
| `forget` | `uri` | `recursive` | **Irreversible** deletion (confirm with user first; CLI requires `--confirm-delete`) |

## Search & Retrieval

| Tool | Required Args | Key Optional Args | Purpose |
| :--- | :--- | :--- | :--- |
| `find` | `query` | `target_uri`, `context_type`, `level`, `limit`, `min_score`, `read_content` | Fast semantic search |
| `search` | `query` | `target_uri`, `context_type`, `limit`, `mode`, `search_type`, `session_id`, `read_content` | Retrieval with session context & intent analysis |
| `grep` | `uri`, `pattern` (array) | `case_insensitive`, `node_limit` | Exact regex text matching |
| `glob` | `pattern` | `uri` (`viking://`), `node_limit` | Filename pattern matching |
| `rule_search` | `task_context` | `rule_probability_threshold` | Retrieve active OpenViking rules for a task |

## Memory, Resources, Skills & Watches

| Tool | Required Args | Key Optional Args | Purpose |
| :--- | :--- | :--- | :--- |
| `remember` | `messages` (array) | *(none)* | Extract long-term memories asynchronously |
| `add_resource` | *(none; pass `path`/`to`/etc.)* | `path`, `to`, `parent`, `description`, `tags`, `watch_interval`, `acl` | Ingest a file, URL, or repo asynchronously |
| `add_skill` | *(none)* | `data`, `path`, `skills`, `target_uri`, `list_only` | Create, install, or replace a skill in OpenViking |
| `list_watches` | *(none)* | *(none)* | List auto-refresh watch subscriptions |
| `cancel_watch` | `to_uri` | *(none)* | Cancel a watch subscription |

## Access Control, Privacy & Nested MCP Tools

| Tool | Required Args | Key Optional Args | Purpose |
| :--- | :--- | :--- | :--- |
| `get_acl` | `uri` | *(none)* | Read direct, inherited, and effective ACLs |
| `set_acl` | `uri`, `acl` | *(none)* | Update ACL grants (requires manage permission) |
| `list_users` | *(none)* | `query`, `limit`, `page`, `include_credentials` | Find account users for sharing |
| `list_groups` | *(none)* | *(none)* | List shareable group IDs |
| `privacy_tree` | *(none)* | `category` | List saved private credential references |
| `privacy_resolve` | `reference` | *(none)* | Resolve `{{ov_privacy:...}}` placeholder (**sensitive — avoid unless explicitly requested**) |
| `privacy_upsert` | `category`, `target_key`, `values` | *(none)* | Save user-supplied credential into privacy store |
| `find_mcp_tools` | `query` | `limit` | Discover nested MCP tools registered in OpenViking |
| `invoke_mcp_tool` | `tool_uri` | `arguments` | Invoke a nested MCP tool |
