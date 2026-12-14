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

from atomic_write import write_atomically
from plugin_paths import PLUGIN_ROOT

SHIMS_DIR = PLUGIN_ROOT / "shims"
SESSION_ENVIRONMENT_SCRIPT = PLUGIN_ROOT / "hooks" / "session_environment.sh"


def project_dir() -> str:
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def session_environment_command() -> str:
    script = str(SESSION_ENVIRONMENT_SCRIPT)
    python = str(Path(sys.executable).resolve())
    return shlex.join([".", script, str(SHIMS_DIR), project_dir(), python])


def is_plugin_line(line: str) -> bool:
    try:
        words = shlex.split(line)
    except ValueError:
        return False
    if len(words) < 3 or words[0] != ".":
        return False
    script, shims = Path(words[1]), Path(words[2])
    return (
        script.parent.name == "hooks"
        and script.name == SESSION_ENVIRONMENT_SCRIPT.name
        and shims.name == SHIMS_DIR.name
        and script.parent.parent == shims.parent
    )


def without_plugin_lines(text: str) -> str:
    kept = [line for line in text.splitlines() if not is_plugin_line(line)]
    return "".join(f"{line}\n" for line in kept)


def write_if_changed(path: Path, text: str) -> None:
    if path.read_text() != text:
        write_atomically(path, text)


def main() -> None:
    env_file = os.environ.get("CLAUDE_ENV_FILE")
    if os.name != "posix" or not env_file:
        return
    env_path = Path(env_file)
    env_path.touch()
    for hook_file in sorted(
        {env_path, *env_path.parent.glob("sessionstart-hook-*.sh")}
    ):
        cleaned = without_plugin_lines(hook_file.read_text())
        if hook_file == env_path:
            cleaned += session_environment_command() + "\n"
        write_if_changed(hook_file, cleaned)


if __name__ == "__main__":
    main()
