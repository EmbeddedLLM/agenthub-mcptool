"""Command-line interface for agenthub-mcptool."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Sequence

from .agentkanban import AgentKanbanClient
from .client import MCPError, MCPHttpClient, extract_tool_text
from .config import (
    DEFAULT_ENV_FILE,
    DEFAULT_SERVER_URLS,
    SERVER_PREFIXES,
    ConfigError,
    load_server_config,
)
from .llm_knowledge import LLMKnowledgeClient

SECURITY_NOTICE = """\
SECURITY REMINDER (Sandbox API Key Hygiene):
  - API keys in this sandbox are NOT fully isolated from AI agents that can run
    shell commands or read local files.
  - Treat keys configured here as scoped, replaceable credentials.
  - NEVER paste API keys into an AI agent chat prompt or commit them to Git.
  - You can rotate or revoke your own API keys at any time — do so promptly
    after sensitive sessions or if you suspect accidental exposure or prompt injection.
"""


def _print_result(result: dict[str, Any], *, raw: bool) -> None:
    if raw:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(extract_tool_text(result))


def _repo_skills_dir() -> Path | None:
    """Locate the bundled skills/ directory when running from a source checkout."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "skills"
        if candidate.is_dir() and (candidate / "agentkanban" / "SKILL.md").is_file():
            return candidate
    return None


def _cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.env_file).expanduser() if args.env_file else DEFAULT_ENV_FILE
    print(SECURITY_NOTICE)
    print(f"This interactive setup writes your MCP URLs and API keys to:\n  {target}\n")

    if not sys.stdin.isatty() and not args.non_interactive:
        print(
            "Refusing to run 'init' from a non-interactive shell (e.g. an AI agent tool call).\n"
            "Run 'agenthub-mcptool init' yourself in an interactive terminal, or configure environment variables out-of-band.",
            file=sys.stderr,
        )
        return 2

    lines = [
        "# agenthub-mcptool user credentials (mode 0600 — DO NOT COMMIT TO GIT)",
        "# Rotate or revoke these API keys anytime if exposed or no longer needed.",
        "",
    ]

    for server_name, prefix in SERVER_PREFIXES.items():
        default_url = DEFAULT_SERVER_URLS[server_name]
        print(f"--- {server_name} ---")
        url = input(f"{prefix}_MCP_URL [{default_url}]: ").strip() or default_url
        api_key = getpass.getpass(f"{prefix}_API_KEY (hidden input; leave blank to skip): ").strip()
        if not api_key:
            continue
        auth_header = input(f"{prefix}_AUTH_HEADER [Authorization]: ").strip() or "Authorization"
        default_scheme = "Bearer" if auth_header.lower() == "authorization" else ""
        auth_scheme = input(f"{prefix}_AUTH_SCHEME [{default_scheme or 'none'}]: ").strip()
        if not auth_scheme:
            auth_scheme = default_scheme
        elif auth_scheme.lower() == "none":
            auth_scheme = ""

        lines.append(f"{prefix}_MCP_URL={url}")
        lines.append(f"{prefix}_API_KEY={api_key}")
        lines.append(f"{prefix}_AUTH_HEADER={auth_header}")
        lines.append(f"{prefix}_AUTH_SCHEME={auth_scheme}")
        lines.append("")

    target.parent.mkdir(parents=True, exist_ok=True)
    # Create/overwrite with 0600 permissions atomically on POSIX.
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(target, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines).rstrip() + "\n")
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    if os.name == "posix":
        os.chmod(target, 0o600)

    print(f"\nSaved configuration to {target} (permissions: 0600).")
    print("Verify connectivity with: agenthub-mcptool doctor")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    env_file = Path(args.env_file).expanduser() if args.env_file else None
    servers = [args.server] if args.server else list(SERVER_PREFIXES.keys())
    overall_ok = True

    for server in servers:
        print(f"=== {server} ===")
        try:
            cfg = load_server_config(server, env_file=env_file)
        except ConfigError as exc:
            print(f"  status: NOT CONFIGURED ({exc})")
            overall_ok = False
            continue

        for k, v in cfg.masked_summary().items():
            print(f"  {k}: {v}")

        if args.offline:
            print("  connectivity: skipped (--offline)")
            continue

        try:
            with MCPHttpClient(cfg) as client:
                tools = client.list_tools()
                server_info = client.server_info
            print(f"  connectivity: OK (serverInfo={server_info}, tools={len(tools)})")
        except MCPError as exc:
            print(f"  connectivity: FAILED ({exc})")
            overall_ok = False

    return 0 if overall_ok else 1


def _cmd_install_skills(args: argparse.Namespace) -> int:
    source_dir = Path(args.source).expanduser() if args.source else _repo_skills_dir()
    if source_dir is None or not source_dir.is_dir():
        print(
            "Could not locate bundled skills/ directory. Pass --source /path/to/repo/skills.",
            file=sys.stderr,
        )
        return 1

    target_dir = Path(args.target).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    installed: list[str] = []
    for skill_dir in sorted(source_dir.iterdir()):
        if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").is_file():
            continue
        dest = target_dir / skill_dir.name
        if dest.exists() or dest.is_symlink():
            if not args.force:
                print(f"Skipping existing skill (use --force to overwrite): {dest}")
                continue
            if dest.is_symlink() or dest.is_file():
                dest.unlink()
            else:
                shutil.rmtree(dest)

        if args.symlink:
            dest.symlink_to(skill_dir.resolve())
        else:
            shutil.copytree(skill_dir, dest)
        installed.append(str(dest))

    if installed:
        print("Installed skills:")
        for item in installed:
            print(f"  - {item}")
    else:
        print("No skills were installed.")
    return 0


def _cmd_tools(args: argparse.Namespace) -> int:
    env_file = Path(args.env_file).expanduser() if args.env_file else None
    cfg = load_server_config(args.server, env_file=env_file)
    with MCPHttpClient(cfg) as client:
        tools = client.list_tools()

    if args.raw:
        print(json.dumps(tools, indent=2, ensure_ascii=False))
    else:
        for tool in tools:
            name = tool.get("name", "<unnamed>")
            desc = (tool.get("description") or "").splitlines()
            summary = desc[0] if desc else ""
            print(f"{name}: {summary}" if summary else name)
    return 0


def _cmd_call(args: argparse.Namespace) -> int:
    env_file = Path(args.env_file).expanduser() if args.env_file else None
    if args.json_file:
        arguments = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    elif args.json:
        arguments = json.loads(args.json)
    else:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ConfigError("Tool arguments must be a JSON object.")

    cfg = load_server_config(args.server, env_file=env_file)
    with MCPHttpClient(cfg) as client:
        result = client.call_tool(args.tool, arguments)
    _print_result(result, raw=args.raw)
    return 0


def _cmd_kanban(args: argparse.Namespace) -> int:
    env_file = Path(args.env_file).expanduser() if args.env_file else None
    with AgentKanbanClient.from_env(env_file=env_file) as client:
        action = args.kanban_cmd
        if action == "identity":
            res = client.get_identity()
        elif action == "statuses":
            res = client.list_statuses()
        elif action == "issues":
            res = client.list_issues(
                status_id=args.status_id,
                search=args.search,
                limit=args.limit,
                offset=args.offset,
            )
        elif action == "create":
            res = client.create_issue(
                title=args.title,
                status_id=args.status_id,
                description=args.description,
            )
        elif action == "move":
            res = client.move_issue(issue_id=args.issue_id, status_id=args.status_id)
        elif action == "assign":
            res = client.assign_issue(
                issue_id=args.issue_id,
                assignee_user_id=args.assignee_user_id,
            )
        elif action == "comment":
            res = client.add_comment(issue_id=args.issue_id, message=args.message)
        else:
            raise ConfigError(f"Unknown kanban subcommand: {action}")
    _print_result(res, raw=args.raw)
    return 0


def _cmd_knowledge(args: argparse.Namespace) -> int:
    env_file = Path(args.env_file).expanduser() if args.env_file else None
    with LLMKnowledgeClient.from_env(env_file=env_file) as client:
        action = args.knowledge_cmd
        if action == "health":
            res = client.health()
        elif action == "ls":
            res = client.list(
                uri=args.uri,
                recursive=args.recursive,
                offset=args.offset,
                limit=args.limit,
                sort_by=args.sort_by,
                sort_order=args.sort_order,
            )
        elif action == "tree":
            res = client.tree(
                uri=args.uri,
                level_limit=args.level_limit,
                include_abstract=args.include_abstract,
                offset=args.offset,
                limit=args.limit,
            )
        elif action == "read":
            if len(args.uris) == 1:
                res = client.read(uri=args.uris[0], offset=args.offset, limit=args.limit)
            else:
                res = client.read(uris=args.uris, offset=args.offset, limit=args.limit)
        elif action == "write":
            if args.file:
                content = Path(args.file).read_text(encoding="utf-8")
            elif args.content is not None:
                content = args.content
            else:
                raise ConfigError("Provide either --content or --file for 'knowledge write'.")
            res = client.write(uri=args.uri, content=content, mode=args.mode, wait=args.wait)
        elif action == "edit":
            res = client.edit(
                uri=args.uri,
                old_string=args.old_string,
                new_string=args.new_string,
                replace_all=args.replace_all,
                wait=args.wait,
            )
        elif action == "find":
            res = client.find(
                query=args.query,
                target_uri=args.target_uri,
                context_type=args.context_type,
                limit=args.limit,
                min_score=args.min_score,
                read_content=args.read_content,
            )
        elif action == "search":
            res = client.search(
                query=args.query,
                target_uri=args.target_uri,
                context_type=args.context_type,
                limit=args.limit,
                mode=args.mode,
                read_content=args.read_content,
            )
        elif action == "grep":
            res = client.grep(
                uri=args.uri,
                pattern=args.pattern,
                case_insensitive=args.case_insensitive,
                node_limit=args.node_limit,
            )
        elif action == "glob":
            res = client.glob(pattern=args.pattern, uri=args.uri, node_limit=args.node_limit)
        elif action == "remember":
            res = client.remember(messages=[{"role": args.role, "content": args.message}])
        elif action == "forget":
            if not args.confirm_delete:
                print(
                    "Refusing irreversible 'forget' without --confirm-delete. "
                    "Confirm with the user first, then re-run with --confirm-delete.",
                    file=sys.stderr,
                )
                return 2
            res = client.forget(uri=args.uri, recursive=args.recursive)
        elif action == "download":
            res = client.download(uri=args.uri)
        else:
            raise ConfigError(f"Unknown knowledge subcommand: {action}")
    _print_result(res, raw=args.raw)
    return 0


def _add_kanban_subparsers(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    subparsers.add_parser("identity", help="Return authenticated member ID and project")
    subparsers.add_parser("statuses", help="List Kanban columns for the project")

    p_issues = subparsers.add_parser("issues", help="List or search issues")
    p_issues.add_argument("--status-id", default=None)
    p_issues.add_argument("--search", default=None)
    p_issues.add_argument("--limit", type=int, default=None)
    p_issues.add_argument("--offset", type=int, default=None)

    p_create = subparsers.add_parser("create", help="Create a new issue")
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--status-id", required=True)
    p_create.add_argument("--description", default=None)

    p_move = subparsers.add_parser("move", help="Move an issue to another status column")
    p_move.add_argument("--issue-id", required=True)
    p_move.add_argument("--status-id", required=True)

    p_assign = subparsers.add_parser("assign", help="Assign an issue (defaults to self)")
    p_assign.add_argument("--issue-id", required=True)
    p_assign.add_argument("--assignee-user-id", default=None)

    p_comment = subparsers.add_parser("comment", help="Add a handoff comment to an issue")
    p_comment.add_argument("--issue-id", required=True)
    p_comment.add_argument("--message", required=True)


def _add_knowledge_subparsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    subparsers.add_parser("health", help="Check OpenViking server health")

    p_ls = subparsers.add_parser("ls", help="List entries under a viking:// directory")
    p_ls.add_argument("uri", nargs="?", default="viking://")
    p_ls.add_argument("--recursive", action="store_true")
    p_ls.add_argument("--offset", type=int, default=0)
    p_ls.add_argument("--limit", type=int, default=None)
    p_ls.add_argument("--sort-by", choices=["name", "mtime"], default=None)
    p_ls.add_argument("--sort-order", choices=["asc", "desc"], default=None)

    p_tree = subparsers.add_parser("tree", help="Show a directory tree under a viking:// URI")
    p_tree.add_argument("uri", nargs="?", default="viking://")
    p_tree.add_argument("--level-limit", type=int, default=3)
    p_tree.add_argument("--include-abstract", action="store_true")
    p_tree.add_argument("--offset", type=int, default=0)
    p_tree.add_argument("--limit", type=int, default=None)

    p_read = subparsers.add_parser("read", help="Read one or more viking:// files")
    p_read.add_argument("uris", nargs="+")
    p_read.add_argument("--offset", type=int, default=0)
    p_read.add_argument("--limit", type=int, default=-1)

    p_write = subparsers.add_parser("write", help="Write text to a viking:// file")
    p_write.add_argument("--uri", required=True)
    p_write.add_argument("--content", default=None)
    p_write.add_argument("--file", default=None, help="Read content from a local UTF-8 file")
    p_write.add_argument("--mode", choices=["replace", "append"], default="replace")
    p_write.add_argument("--wait", action="store_true")

    p_edit = subparsers.add_parser("edit", help="Exact string edit on an existing viking:// file")
    p_edit.add_argument("--uri", required=True)
    p_edit.add_argument("--old-string", required=True)
    p_edit.add_argument("--new-string", required=True)
    p_edit.add_argument("--replace-all", action="store_true")
    p_edit.add_argument("--wait", action="store_true")

    p_find = subparsers.add_parser("find", help="Fast semantic retrieval without session context")
    p_find.add_argument("query")
    p_find.add_argument("--target-uri", default="")
    p_find.add_argument("--context-type", action="append", default=None)
    p_find.add_argument("--limit", type=int, default=10)
    p_find.add_argument("--min-score", type=float, default=0.35)
    p_find.add_argument("--read-content", action="store_true")

    p_search = subparsers.add_parser("search", help="Semantic retrieval with intent analysis")
    p_search.add_argument("query")
    p_search.add_argument("--target-uri", default="")
    p_search.add_argument("--context-type", action="append", default=None)
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--mode", default="list")
    p_search.add_argument("--read-content", action="store_true")

    p_grep = subparsers.add_parser("grep", help="Regex search in viking:// files")
    p_grep.add_argument("--uri", required=True)
    p_grep.add_argument("--pattern", action="append", required=True)
    p_grep.add_argument("--case-insensitive", action="store_true")
    p_grep.add_argument("--node-limit", type=int, default=10)

    p_glob = subparsers.add_parser("glob", help="Filename glob search under a viking:// URI")
    p_glob.add_argument("--pattern", required=True)
    p_glob.add_argument("--uri", default="viking://")
    p_glob.add_argument("--node-limit", type=int, default=100)

    p_remember = subparsers.add_parser("remember", help="Submit a message for memory extraction")
    p_remember.add_argument("--message", required=True)
    p_remember.add_argument("--role", default="user")

    p_forget = subparsers.add_parser("forget", help="Permanently delete a viking:// URI")
    p_forget.add_argument("--uri", required=True)
    p_forget.add_argument("--recursive", action="store_true")
    p_forget.add_argument(
        "--confirm-delete",
        action="store_true",
        help="Required explicit confirmation for irreversible deletion",
    )

    p_dl = subparsers.add_parser("download", help="Get a short-lived download URL for a file")
    p_dl.add_argument("--uri", required=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agenthub-mcptool",
        description=(
            "Zero-dependency Python MCP Streamable HTTP bridge for agentkanban and llm-knowledge. "
            "API keys are loaded from environment variables or a 0600 secrets file (never CLI flags)."
        ),
    )
    parser.add_argument(
        "--env-file",
        default=None,
        help=f"Optional secrets env file (default: {DEFAULT_ENV_FILE})",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Print raw JSON-RPC MCP tool result instead of formatted text",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Interactively configure MCP URLs and API keys (human-only)")
    p_init.add_argument(
        "--non-interactive",
        action="store_true",
        help="Allow reading from stdin even if not attached to a TTY (for tests only)",
    )
    p_init.set_defaults(func=_cmd_init)

    p_doc = sub.add_parser("doctor", help="Check config & connectivity without revealing API keys")
    p_doc.add_argument("server", nargs="?", default=None, help="Optional single server name")
    p_doc.add_argument("--offline", action="store_true", help="Validate config without network calls")
    p_doc.set_defaults(func=_cmd_doctor)

    p_skills = sub.add_parser("install-skills", help="Install bundled Agent Skills into a directory")
    p_skills.add_argument(
        "--target",
        default=".agents/skills",
        help="Destination skills directory (default: .agents/skills)",
    )
    p_skills.add_argument("--source", default=None, help="Override path to skills/ directory")
    p_skills.add_argument("--symlink", action="store_true", help="Symlink skills instead of copying")
    p_skills.add_argument("--force", action="store_true", help="Overwrite existing skill directories")
    p_skills.set_defaults(func=_cmd_install_skills)

    p_tools = sub.add_parser("tools", help="List all tools advertised by an MCP server")
    p_tools.add_argument("server", help="agentkanban | llm-knowledge")
    p_tools.set_defaults(func=_cmd_tools)

    p_call = sub.add_parser("call", help="Invoke any MCP tool dynamically with JSON arguments")
    p_call.add_argument("server", help="agentkanban | llm-knowledge")
    p_call.add_argument("tool", help="Exact MCP tool name")
    p_call.add_argument("--json", default=None, help="JSON object of tool arguments")
    p_call.add_argument("--json-file", default=None, help="Path to JSON file of tool arguments")
    p_call.set_defaults(func=_cmd_call)

    p_kanban = sub.add_parser("kanban", help="AgentKanban MCP shortcuts")
    kanban_sub = p_kanban.add_subparsers(dest="kanban_cmd", required=True)
    _add_kanban_subparsers(kanban_sub)
    p_kanban.set_defaults(func=_cmd_kanban)

    p_know = sub.add_parser("knowledge", help="LLM-Knowledge (OpenViking) MCP shortcuts")
    know_sub = p_know.add_subparsers(dest="knowledge_cmd", required=True)
    _add_knowledge_subparsers(know_sub)
    p_know.set_defaults(func=_cmd_knowledge)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ConfigError, MCPError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def _forward_with_global_flags(subcommand: str, argv: Sequence[str] | None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    prefix: list[str] = []
    rest: list[str] = []
    i = 0
    while i < len(raw_args):
        arg = raw_args[i]
        if arg == "--raw":
            prefix.append(arg)
            i += 1
        elif arg == "--env-file" and i + 1 < len(raw_args):
            prefix.extend([arg, raw_args[i + 1]])
            i += 2
        elif arg.startswith("--env-file="):
            prefix.append(arg)
            i += 1
        else:
            rest.append(arg)
            i += 1
    return main([*prefix, subcommand, *rest])


def main_kanban(argv: Sequence[str] | None = None) -> int:
    return _forward_with_global_flags("kanban", argv)


def main_knowledge(argv: Sequence[str] | None = None) -> int:
    return _forward_with_global_flags("knowledge", argv)


if __name__ == "__main__":
    raise SystemExit(main())
