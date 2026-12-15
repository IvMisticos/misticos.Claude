from pathlib import Path

from conftest import home_environment, run_json_hook
from json_values import JsonObject

NOTE = Path(__file__).resolve().parent.parent / "hooks" / "note.py"


def test_agent_roles_note_comes_on_every_call(tmp_path: Path) -> None:
    payload: JsonObject = {"hook_event_name": "SessionStart", "session_id": "s1"}
    for _ in range(3):
        result = run_json_hook(
            NOTE, payload, "agent-roles", env=home_environment(tmp_path)
        )
        assert result is not None
