import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
from conftest import ROOT, without_session_variables

SESSION_ENVIRONMENT = ROOT / "hooks" / "session_environment.py"
SESSION_SHELL_LIBRARY = ROOT / "hooks" / "session_environment.sh"
INTERACTIVE_STYLE_SHELLS = [
    pytest.param(["bash", "-c"], id="bash"),
    pytest.param(["zsh", "-f", "-c"], id="zsh"),
]
POSIX_MODE_SHELLS = [
    pytest.param(["bash", "--posix", "-c"], id="bash-posix"),
    pytest.param(["zsh", "--emulate", "sh", "-f", "-c"], id="zsh-sh"),
]
SESSION_SHELLS = pytest.mark.parametrize("shell", INTERACTIVE_STYLE_SHELLS)
SESSION_AND_POSIX_SHELLS = pytest.mark.parametrize(
    "shell", [*INTERACTIVE_STYLE_SHELLS, *POSIX_MODE_SHELLS]
)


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


@SESSION_SHELLS
def test_records_the_shell_identity_as_the_harness_identity(
    tmp_path: Path, shell: list[str]
) -> None:
    environment = without_session_variables(os.environ)
    env_file = recorded_session(tmp_path, environment)
    recorded = subprocess.run(
        [*shell, f"source {env_file}; echo $HARNESS_GIT_IDENTITY"],
        env={**environment, "GIT_AUTHOR_EMAIL": "shell@example.com"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert recorded.stdout == "|shell@example.com||\n"


@SESSION_SHELLS
def test_names_the_project(tmp_path: Path, shell: list[str]) -> None:
    project = tmp_path / "project with 'quotes'"
    environment = without_session_variables(os.environ)
    env_file = recorded_session(tmp_path, environment, CLAUDE_PROJECT_DIR=str(project))
    named = subprocess.run(
        [*shell, f'source {env_file}; printf %s "$HARNESS_PROJECT_DIR"'],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert named.stdout == str(project)


@SESSION_SHELLS
def test_exports_the_python_that_ran_the_hook(tmp_path: Path, shell: list[str]) -> None:
    environment = without_session_variables(os.environ)
    env_file = recorded_session(tmp_path, environment)
    exported = subprocess.run(
        [*shell, f"source {env_file}; echo $HARNESS_HOOK_PYTHON"],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert exported.stdout == f"{Path(sys.executable).resolve()}\n"


@SESSION_SHELLS
def test_mise_shims_follow_the_plugin_shims_after_every_source(
    tmp_path: Path, shell: list[str]
) -> None:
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
            *shell,
            f"source {env_file}; mkdir -p {mise_shims}; source {env_file}; echo $PATH",
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    shims = ROOT / "shims"
    assert sourced.stdout == f"{shims}:{mise_shims}:/usr/bin:/bin\n"


@SESSION_AND_POSIX_SHELLS
def test_missing_identity_library_leaves_the_environment_untouched(
    tmp_path: Path, shell: list[str]
) -> None:
    shims = tmp_path / "shims"
    shims.mkdir()
    sourced = subprocess.run(
        [
            *shell,
            f'. {SESSION_SHELL_LIBRARY} {shims} /project; echo "after:${{HARNESS_GIT_IDENTITY+set}}:$PATH"',
        ],
        env={**without_session_variables(os.environ), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert sourced.stdout == "after::/usr/bin:/bin\n"


@SESSION_SHELLS
def test_shim_accepts_the_identity_the_session_environment_recorded(
    tmp_path: Path, shell: list[str]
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
            *shell,
            f"source {env_file}; git -C {project} commit -q --allow-empty -m test",
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert committed.returncode == 0, committed.stderr
    commit_as_other_author = (
        f"GIT_AUTHOR_EMAIL=other@example.com git -C {project} commit -q -m test"
        " --allow-empty"
    )
    changed = subprocess.run(
        [
            *shell,
            f"source {env_file}; {commit_as_other_author}",
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert changed.returncode == 1
    assert "keep the git identity" in changed.stderr


@SESSION_SHELLS
def test_plugin_shims_stay_ahead_of_activated_mise_tools(
    tmp_path: Path, shell: list[str]
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_mise = fake_bin / "mise"
    fake_mise.write_text(
        '#!/bin/sh\necho "export MISE_SHELL=$2; export PATH=/mise/tool:\\$PATH"\n'
    )
    fake_mise.chmod(0o755)
    environment = {
        **without_session_variables(os.environ),
        "HOME": str(tmp_path / "home"),
        "PATH": f"{fake_bin}:/usr/bin:/bin",
    }
    env_file = recorded_session(tmp_path, environment)
    sourced = subprocess.run(
        [*shell, f'source {env_file}; echo "$MISE_SHELL:$PATH"'],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    shims = ROOT / "shims"
    assert sourced.stdout == f"{shell[0]}:{shims}:/mise/tool:{fake_bin}:/usr/bin:/bin\n"


@pytest.mark.skipif(shutil.which("mise") is None, reason="mise is not installed")
@SESSION_SHELLS
def test_mise_environment_reaches_the_shell(tmp_path: Path, shell: list[str]) -> None:
    project = tmp_path / "project"
    project.mkdir()
    config = project / "mise.toml"
    config.write_text('[env]\nFROM_MISE_TOML = "present"\n')
    environment = {
        **without_session_variables(os.environ),
        "HOME": str(tmp_path / "home"),
        "MISE_DATA_DIR": str(tmp_path / "mise-data"),
        "MISE_TRUSTED_CONFIG_PATHS": str(project),
        "PATH": f"{Path(str(shutil.which('mise'))).parent}:/usr/bin:/bin",
    }
    env_file = recorded_session(tmp_path, environment)
    sourced = subprocess.run(
        [*shell, f'cd {project}; source {env_file}; echo "$FROM_MISE_TOML"'],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert sourced.stdout == "present\n"


def stale_line(version: str) -> str:
    script = ROOT.parent / version / "hooks" / "session_environment.sh"
    return shlex.join([".", str(script), "/old/shims", "/project", "/old/python"])


def test_drops_lines_this_plugin_wrote_for_other_versions(tmp_path: Path) -> None:
    environment = without_session_variables(os.environ)
    env_file = tmp_path / "session.sh"
    foreign = "export OTHER_PLUGIN=1"
    lookalike = shlex.join(
        [".", "/elsewhere/v1/hooks/session_environment.sh", "/s", "/p", "/py"]
    )
    env_file.write_text(
        f"{stale_line('v1')}\n{foreign}\n{stale_line('v2')}\n{lookalike}\n"
    )
    for _ in range(2):
        subprocess.run(
            [sys.executable, SESSION_ENVIRONMENT],
            env={**environment, "CLAUDE_ENV_FILE": str(env_file)},
            check=True,
        )
    lines = env_file.read_text().splitlines()
    assert lines[:2] == [foreign, lookalike]
    assert len(lines) == 3
    assert str(ROOT / "hooks" / "session_environment.sh") in lines[2]
