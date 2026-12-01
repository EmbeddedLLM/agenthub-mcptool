# agenthub-mcptool

A **zero-dependency Python 3.10+ client, CLI, and installable Agent Skills bundle** for interacting with the **`agentkanban`** and **`llm-knowledge` (OpenViking)** MCP servers in sandboxes that do **not** have native MCP connector support.

## Why This Exists

Some agent sandboxes cannot mount native MCP connectors, yet they **can** run Python scripts and install **Agent Skills** (`SKILL.md`). This repository bridges that gap by:

- Speaking the **MCP Streamable HTTP (`2025-03-26`)** protocol over JSON-RPC 2.0 (supporting both `application/json` and `text/event-stream` SSE responses, plus `Mcp-Session-Id` management) using **only Python's standard library** — no `pip` network access required at runtime.
- Providing typed Python clients and ergonomic CLI commands for **`agentkanban`** (7 tools) and **`llm-knowledge`** (27 tools), plus dynamic `tools` / `call` commands for any new tools added server-side.
- Shipping ready-to-install Agent Skills under `skills/agentkanban/` and `skills/llm-knowledge/`.

---

## Security & API Key Hygiene (Read Before Setup)

> **Important: API keys in a Python/CLI sandbox are NOT fully isolated from AI agents.**

In a native host-side MCP connector, the host holds your API keys outside the sandbox. When running a Python client *inside* the sandbox instead, the AI agent's shell tools share the same filesystem and process environment as this CLI. That means:

- A misbehaving command or a **prompt injection** hidden inside untrusted text (such as a Kanban issue comment, a knowledge base document, or a web page) could potentially attempt to read local `.env` files, inspect `env`/`printenv`, or echo secrets into chat transcripts.

### What You Should Do (Your Keys Can Be Rotated & Revoked Anytime)

Because you provide — and control — your own API keys, treat keys given to a sandboxed AI agent as **scoped, replaceable credentials**, not permanent master keys:

1. **Never paste API keys into an AI agent chat prompt.** Configure them yourself out-of-band (either via your sandbox's secret environment variable UI, or by running `agenthub-mcptool init` in your own terminal).
2. **Store keys outside the Git repo with `0600` permissions.** `agenthub-mcptool init` saves keys to `~/.config/agenthub-mcptool/secrets.env` (`chmod 600`). Never commit `.env` or secret files to Git.
3. **Use least-privilege / scoped keys** where possible (e.g., project-scoped AgentKanban credentials).
4. **Rotate or revoke your keys promptly** whenever:
   - You suspect a key was printed in terminal output, logs, or an agent conversation.
   - You notice suspicious prompt-injection text in Kanban issues or knowledge documents.
   - You finish a sensitive task, hand off a workspace, or stop using the sandbox.
   - Simply as routine hygiene — rotating/revoking takes seconds and invalidates any previously leaked key.

### Built-In Guardrails in This Project

These reduce accidental leaks (though they cannot replace key scoping and rotation):

- **No `--api-key` CLI flags** — prevents keys from leaking into shell history or `ps` output.
- **Automatic secret redaction** — API keys and `Bearer` tokens are scrubbed from HTTP errors, JSON-RPC errors, and `doctor` output.
- **Permission warnings** — warns on `stderr` if a secrets file is readable by group/others (`chmod 600` reminder).
- **Human-only `init`** — refuses interactive key setup from non-TTY agent shells.
- **Skill safety rules** — bundled `SKILL.md` files instruct agents never to inspect env files or `printenv`, to treat MCP content as untrusted data, and to confirm before destructive actions (`forget` requires `--confirm-delete`).

See [SECURITY.md](./SECURITY.md) for the full threat model and key rotation checklist.

---

## Quick Start

### Option A: Zero-Dependency Run (No `pip` Required)

```bash
git clone https://github.com/EmbeddedLLM/agenthub-mcptool.git
cd agenthub-mcptool

# Run directly with Python 3.10+ stdlib only:
PYTHONPATH=src python3 -m agenthub_mcptool --help
```

### Option B: Install from GitHub or Local Checkout (Exposes CLI Commands on `PATH`)

```bash
# Install directly from GitHub:
pip install git+https://github.com/EmbeddedLLM/agenthub-mcptool.git
# Or from a local clone:
pip install -e .
# or: uv tool install .

agenthub-mcptool --help
agentkanban-cli --help
llm-knowledge-cli --help
```

### 1. Configure Your API Keys (Out-of-Band)

Both MCP server URLs are built in as defaults (and can still be overridden via env vars):
- **`agentkanban`**: `https://agentkanban.embeddedllm.com/mcp`
- **`llm-knowledge`**: `https://llm-knowledge.embeddedllm.com/mcp`

Run the interactive human setup in your own terminal (API key input is hidden and saved with `chmod 600` to `~/.config/agenthub-mcptool/secrets.env`):

```bash
agenthub-mcptool init
```

Or inject environment variables via your sandbox's secret settings (see [.env.example](./.env.example)):

```bash
export AGENTKANBAN_API_KEY="your-key"
export LLM_KNOWLEDGE_API_KEY="your-key"

# Optional URL overrides (defaults shown):
# export AGENTKANBAN_MCP_URL="https://agentkanban.embeddedllm.com/mcp"
# export LLM_KNOWLEDGE_MCP_URL="https://llm-knowledge.embeddedllm.com/mcp"
```

> **Custom auth headers:** By default the client sends `Authorization: Bearer <API_KEY>`. If a server expects a different header (for example `X-API-Key`), set:
> ```bash
> export LLM_KNOWLEDGE_AUTH_HEADER="X-API-Key"
> export LLM_KNOWLEDGE_AUTH_SCHEME=""
> ```

### 2. Verify Connectivity Safely

```bash
agenthub-mcptool doctor
```

`doctor` prints masked credential status (`set (len=..., redacted)`) and performs an MCP `initialize` + `tools/list` check without ever displaying your keys.

---

## Installing the Agent Skills

This repository ships two standard `SKILL.md` packages under [`skills/`](./skills/):

- `skills/agentkanban/` — Kanban workflow, scripts, and tool reference
- `skills/llm-knowledge/` — OpenViking (`viking://`) workflow, scripts, and tool reference

### Install via CLI

Install into your project's `.agents/skills/` directory (default) or a global skills directory:

```bash
# Project-local skills
agenthub-mcptool install-skills --target .agents/skills

# Global skills (e.g. Antigravity or shared agent config)
agenthub-mcptool install-skills --target ~/.gemini/config/skills
# or: agenthub-mcptool install-skills --target ~/.agents/skills
```

Pass `--symlink` if you want edits in the repo to reflect immediately, or `--force` to update an existing installation.

### Install via Skill Installers (GitHub)

Because the skills live in the standard `skills/<skill-name>/SKILL.md` layout, skill installers that accept a GitHub repository can install `agentkanban` and `llm-knowledge` directly from `https://github.com/EmbeddedLLM/agenthub-mcptool`:

```bash
npx skills add EmbeddedLLM/agenthub-mcptool
```

If `agenthub-mcptool` is not `pip`-installed in the sandbox, set `AGENTHUB_MCPTOOL_REPO=/path/to/agenthub-mcptool` so the skill helper scripts can locate `src/agenthub_mcptool`.

---

## Usage Examples

### AgentKanban CLI

```bash
agenthub-mcptool kanban identity
agenthub-mcptool kanban statuses
agenthub-mcptool kanban issues --limit 20
agenthub-mcptool kanban issues --search "timeout"
agenthub-mcptool kanban create --title "Investigate retry loop" --status-id "<STATUS_UUID>"
agenthub-mcptool kanban move --issue-id "<ISSUE_UUID>" --status-id "<STATUS_UUID>"
agenthub-mcptool kanban assign --issue-id "<ISSUE_UUID>"
agenthub-mcptool kanban comment --issue-id "<ISSUE_UUID>" --message "Root cause identified."
```

### LLM-Knowledge (OpenViking) CLI

```bash
agenthub-mcptool knowledge health
agenthub-mcptool knowledge ls viking://
agenthub-mcptool knowledge tree viking://resources --level-limit 2
agenthub-mcptool knowledge read viking://user/notes.md
agenthub-mcptool knowledge find "deployment runbook" --limit 5
agenthub-mcptool knowledge search "API authentication" --read-content
agenthub-mcptool knowledge grep --uri viking://resources --pattern "TODO"
agenthub-mcptool knowledge glob --pattern "**/*.md"
agenthub-mcptool knowledge write --uri viking://user/scratch.md --content "Hello"
agenthub-mcptool knowledge edit --uri viking://user/scratch.md --old-string "Hello" --new-string "Hello world"
agenthub-mcptool knowledge remember --message "Always run unittest before pushing."
agenthub-mcptool knowledge download --uri viking://resources/spec.pdf
# Irreversible deletion requires explicit confirmation:
agenthub-mcptool knowledge forget --uri viking://user/old.md --confirm-delete
```

### Dynamic Tool Calls (Any MCP Tool)

```bash
agenthub-mcptool tools agentkanban
agenthub-mcptool tools llm-knowledge
agenthub-mcptool call llm-knowledge rule_search --json '{"task_context": "security review"}'
```

### Python Library API

```python
from agenthub_mcptool import AgentKanbanClient, LLMKnowledgeClient
from agenthub_mcptool.client import extract_tool_text

with AgentKanbanClient.from_env() as kanban:
    print(extract_tool_text(kanban.list_statuses()))

with LLMKnowledgeClient.from_env() as kb:
    print(extract_tool_text(kb.list(uri="viking://")))
```

---

## Running Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
