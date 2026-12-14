#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# [tool.ty.environment]
# root = ["."]
# ///

import io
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


def is_plugin_line(line: bytes) -> bool:
    try:
        words = shlex.split(line.decode(errors="surrogateescape"))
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


def without_plugin_lines(content: bytes) -> bytes:
    lines = io.BytesIO(content).readlines()
    return b"".join(line for line in lines if not is_plugin_line(line))


def with_current_line(content: bytes) -> bytes:
    separator = b"" if content.endswith(b"\n") or not content else b"\n"
    command = session_environment_command().encode(errors="surrogateescape")
    return content + separator + command + b"\n"


def clean_other_hook_file(path: Path) -> None:
    content = path.read_bytes()
    cleaned = without_plugin_lines(content)
    if cleaned != content:
        with path.open("wb") as hook_file:
            hook_file.write(cleaned)


def record_in_env_file(path: Path) -> None:
    content = path.read_bytes()
    updated = with_current_line(without_plugin_lines(content))
    if updated != content:
        write_atomically(path, updated)


def main() -> None:
    env_file = os.environ.get("CLAUDE_ENV_FILE")
    if os.name != "posix" or not env_file:
        return
    env_path = Path(env_file)
    env_path.touch()
    other_files = set(env_path.parent.glob("sessionstart-hook-*.sh")) - {env_path}
    for hook_file in sorted(other_files):
        clean_other_hook_file(hook_file)
    record_in_env_file(env_path)


if __name__ == "__main__":
    main()
