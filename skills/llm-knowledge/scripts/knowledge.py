#!/usr/bin/env python3
"""Helper script for the llm-knowledge (OpenViking) Agent Skill."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _bootstrap_package() -> None:
    try:
        import agenthub_mcptool  # noqa: F401
        return
    except ImportError:
        pass

    candidates: list[Path] = []
    repo_env = os.environ.get("AGENTHUB_MCPTOOL_REPO")
    if repo_env:
        candidates.append(Path(repo_env).expanduser() / "src")

    here = Path(__file__).resolve()
    for parent in here.parents:
        candidates.append(parent / "src")

    for src_dir in candidates:
        if (src_dir / "agenthub_mcptool" / "__init__.py").is_file():
            sys.path.insert(0, str(src_dir))
            return

    print(
        "Error: could not import 'agenthub_mcptool'. Install the package with:\n"
        "  pip install -e /path/to/agenthub-mcptool\n"
        "or set AGENTHUB_MCPTOOL_REPO=/path/to/agenthub-mcptool",
        file=sys.stderr,
    )
    raise SystemExit(1)


def main() -> int:
    _bootstrap_package()
    from agenthub_mcptool.cli import main as bridge_main, main_knowledge

    if len(sys.argv) >= 2 and sys.argv[1] == "--check":
        return bridge_main(["doctor", "llm-knowledge"])
    return main_knowledge(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
