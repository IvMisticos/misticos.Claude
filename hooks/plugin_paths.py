import os
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = Path.home() / ".claude" / "hooks" / "data" / "misticos.Claude"


def project_dir() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
