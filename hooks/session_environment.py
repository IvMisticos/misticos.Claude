#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# [tool.ty.environment]
# root = ["."]
# ///

import os
import shlex
import sys
from pathlib import Path

from plugin_paths import PLUGIN_ROOT

SHIMS_DIR = PLUGIN_ROOT / "shims"
SESSION_ENVIRONMENT_SCRIPT = PLUGIN_ROOT / "hooks" / "session_environment.sh"


def project_dir() -> str:
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def session_environment_command() -> str:
    script = str(SESSION_ENVIRONMENT_SCRIPT)
    python = str(Path(sys.executable).resolve())
    return shlex.join([".", script, str(SHIMS_DIR), project_dir(), python])


def is_other_version_line(line: str) -> bool:
    try:
        words = shlex.split(line)
    except ValueError:
        return False
    if len(words) != 5 or words[0] != ".":
        return False
    script = Path(words[1])
    plugin_root = script.parent.parent
    return (
        script.relative_to(plugin_root)
        == SESSION_ENVIRONMENT_SCRIPT.relative_to(PLUGIN_ROOT)
        and plugin_root.parent == PLUGIN_ROOT.parent
        and plugin_root != PLUGIN_ROOT
    )


def main() -> None:
    env_file = os.environ.get("CLAUDE_ENV_FILE")
    if os.name != "posix" or not env_file:
        return
    env_path = Path(env_file)
    written = env_path.read_text() if env_path.exists() else ""
    line = session_environment_command()
    kept = [
        kept_line
        for kept_line in written.splitlines()
        if not is_other_version_line(kept_line)
    ]
    if line not in kept:
        kept.append(line)
    updated = "".join(f"{kept_line}\n" for kept_line in kept)
    if updated != written:
        env_path.write_text(updated)


if __name__ == "__main__":
    main()
