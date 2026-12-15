import os
import subprocess
import sys
from pathlib import Path

from conftest import ROOT, without_session_variables

SESSION_ENVIRONMENT = ROOT / "hooks" / "session_environment.py"


def test_a_trailing_slash_reaches_the_env_file_unchanged(tmp_path: Path) -> None:
    env_file = tmp_path / "session.sh"
    subprocess.run(
        [sys.executable, SESSION_ENVIRONMENT],
        env={
            **without_session_variables(os.environ),
            "CLAUDE_ENV_FILE": str(env_file),
            "CLAUDE_PROJECT_DIR": "/srv/proj/",
        },
        check=True,
    )
    assert " /srv/proj/ " in env_file.read_text()
