import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
from conftest import ROOT, without_session_variables

SESSION_ENVIRONMENT = ROOT / "hooks" / "session_environment.py"
SESSION_SHELL_LIBRARY = ROOT / "hooks" / "session_environment.sh"


def recorded_session(
    tmp_path: Path, environment: Mapping[str, str], **extra_environment: str
) -> Path:
    env_file = tmp_path / "session.sh"
    subprocess.run(
        [sys.executable, SESSION_ENVIRONMENT],
        env={**environment, "CLAUDE_ENV_FILE": str(env_file), **extra_environment},
        check=True,
    )
    return env_file


def test_records_the_shell_identity_as_the_harness_identity(tmp_path: Path) -> None:
    environment = without_session_variables(os.environ)
    env_file = recorded_session(tmp_path, environment)
    recorded = subprocess.run(
        ["bash", "-c", f"source {env_file}; echo $HARNESS_GIT_IDENTITY"],
        env={**environment, "GIT_AUTHOR_EMAIL": "shell@example.com"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert recorded.stdout == "|shell@example.com||\n"


def test_names_the_project(tmp_path: Path) -> None:
    project = tmp_path / "project with 'quotes'"
    environment = without_session_variables(os.environ)
    env_file = recorded_session(tmp_path, environment, CLAUDE_PROJECT_DIR=str(project))
    named = subprocess.run(
        ["bash", "-c", f'source {env_file}; printf %s "$HARNESS_PROJECT_DIR"'],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert named.stdout == str(project)


def test_exports_the_python_that_ran_the_hook(tmp_path: Path) -> None:
    environment = without_session_variables(os.environ)
    env_file = recorded_session(tmp_path, environment)
    exported = subprocess.run(
        ["bash", "-c", f"source {env_file}; echo $HARNESS_HOOK_PYTHON"],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert exported.stdout == f"{Path(sys.executable).resolve()}\n"


def test_mise_shims_follow_the_plugin_shims_after_every_source(tmp_path: Path) -> None:
    home = tmp_path / "home"
    mise_shims = home / ".local" / "share" / "mise" / "shims"
    environment = {
        **without_session_variables(os.environ),
        "HOME": str(home),
        "PATH": "/usr/bin:/bin",
    }
    environment.pop("MISE_DATA_DIR", None)
    environment.pop("XDG_DATA_HOME", None)
    env_file = recorded_session(tmp_path, environment)
    sourced = subprocess.run(
        [
            "bash",
            "-c",
            f"source {env_file}; mkdir -p {mise_shims}; source {env_file}; echo $PATH",
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    shims = ROOT / "shims"
    assert sourced.stdout == f"{shims}:{mise_shims}:/usr/bin:/bin\n"


@pytest.mark.parametrize("shell", ["bash", "dash"])
def test_missing_identity_library_leaves_the_environment_untouched(
    tmp_path: Path, shell: str
) -> None:
    shims = tmp_path / "shims"
    shims.mkdir()
    sourced = subprocess.run(
        [
            shell,
            "-c",
            f'. {SESSION_SHELL_LIBRARY} {shims} /project; echo "after:${{HARNESS_GIT_IDENTITY+set}}:$PATH"',
            "sh",
            "/outer",
        ],
        env={**without_session_variables(os.environ), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert sourced.stdout == "after::/usr/bin:/bin\n"


def test_leaves_the_path_alone_when_the_shell_drops_the_arguments() -> None:
    sourced = subprocess.run(
        ["bash", "-c", f'. "{SESSION_SHELL_LIBRARY}"; printf %s "$PATH"'],
        env={"PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert sourced.stdout == "/usr/bin:/bin"


def test_shim_accepts_the_identity_the_session_environment_recorded(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    home = tmp_path / "home"
    project.mkdir()
    home.mkdir()
    environment = {
        **without_session_variables(os.environ),
        "HOME": str(home),
        "GIT_AUTHOR_NAME": "Author",
        "GIT_AUTHOR_EMAIL": "author@example.com",
        "GIT_COMMITTER_NAME": "Committer",
        "GIT_COMMITTER_EMAIL": "committer@example.com",
    }
    subprocess.run(["git", "init", "-q", str(project)], env=environment, check=True)
    env_file = recorded_session(tmp_path, environment, CLAUDE_PROJECT_DIR=str(project))
    committed = subprocess.run(
        [
            "bash",
            "-c",
            f"source {env_file}; git -C {project} commit -q --allow-empty -m test",
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert committed.returncode == 0, committed.stderr


def test_plugin_shims_stay_ahead_of_activated_mise_tools(tmp_path: Path) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_mise = fake_bin / "mise"
    fake_mise.write_text(
        "#!/bin/sh\necho 'export MISE_SHELL=bash; export PATH=/mise/tool:$PATH'\n"
    )
    fake_mise.chmod(0o755)
    environment = {
        **without_session_variables(os.environ),
        "HOME": str(tmp_path / "home"),
        "PATH": f"{fake_bin}:/usr/bin:/bin",
    }
    env_file = recorded_session(tmp_path, environment)
    sourced = subprocess.run(
        ["bash", "-c", f'source {env_file}; echo "$MISE_SHELL:$PATH"'],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    shims = ROOT / "shims"
    assert sourced.stdout == f"bash:{shims}:/mise/tool:{fake_bin}:/usr/bin:/bin\n"
