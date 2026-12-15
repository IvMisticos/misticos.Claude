from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import (
    added_context,
    append_json_lines,
    home_environment,
    hook_commands,
    plugin_hook_command,
    run_json_hook,
)
from json_values import JsonObject, JsonValue
from reply_history import Prompt, Reply, transcript_history

ROOT = Path(__file__).resolve().parent.parent
REPLY_NAGS = ROOT / "hooks" / "reply_nags.py"
SHORT = "done"
WAKE_PROMPTS = [
    "<task-notification>\n<task-id>b343utgl5</task-id>",
    '\n<agent-message from="worker">done</agent-message>',
    "Another Claude session sent a message:\ndone",
]


def run_hook(home: Path, payload: JsonObject) -> JsonValue:
    return run_json_hook(REPLY_NAGS, payload, env=home_environment(home))


def nag_text(nag: str | None) -> str:
    assert nag is not None
    return nag


class Transcript:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.count = 0

    def add(self, entry: JsonObject) -> None:
        self.count += 1
        append_json_lines(self.path, {"uuid": f"u{self.count}", **entry})

    def human(self, text: str = "hi") -> None:
        self.add(
            {"type": "user", "origin": {"kind": "human"}, "message": {"content": text}}
        )

    def wake(self, text: str = WAKE_PROMPTS[0]) -> None:
        origin: JsonObject = {"kind": "task-notification"}
        self.add({"type": "user", "origin": origin, "message": {"content": text}})

    def queued(self, kind: str, text: str) -> None:
        origin: JsonObject = {"kind": kind}
        attachment: JsonObject = {
            "type": "queued_command",
            "origin": origin,
            "prompt": text,
        }
        self.add({"type": "attachment", "attachment": attachment})

    def queued_wake(self, text: str = WAKE_PROMPTS[0]) -> None:
        self.queued("task-notification", text)

    def queued_human(self, text: str = "queued") -> None:
        self.queued("human", text)

    def reply(self, text: str, message_id: str | None = None) -> None:
        message_id = message_id or f"m{self.count}"
        content: list[JsonValue] = [{"type": "text", "text": text}]
        message: JsonObject = {
            "id": message_id,
            "model": "claude-opus-5-5",
            "content": content,
        }
        self.add({"type": "assistant", "message": message})

    def tool_call(self, message_id: str | None) -> None:
        content: list[JsonValue] = [
            {"type": "tool_use", "id": "t", "name": "Bash", "input": {}}
        ]
        message: JsonObject = {
            "id": message_id,
            "model": "claude-opus-5-5",
            "content": content,
        }
        self.add({"type": "assistant", "message": message})

    def fire(
        self, home: Path, event: str = "PostToolBatch", **fields: JsonValue
    ) -> str | None:
        payload: JsonObject = {
            "hook_event_name": event,
            "session_id": "s1",
            "transcript_path": str(self.path),
            **fields,
        }
        return added_context(run_hook(home, payload))

    def submit(self, home: Path, prompt: str) -> str | None:
        prompt_id = f"prompt-{self.count}"
        return self.fire(home, "UserPromptSubmit", prompt=prompt, prompt_id=prompt_id)

    def submit_human(self, home: Path, text: str = "hi") -> str | None:
        nag = self.submit(home, text)
        self.human(text)
        return nag


@pytest.fixture
def transcript(tmp_path: Path) -> Transcript:
    return Transcript(tmp_path / "transcript.jsonl")


def test_merges_entries_of_one_message(transcript: Transcript) -> None:
    transcript.human()
    transcript.reply("first half", "m")
    transcript.tool_call("m")
    transcript.reply("second half", "m")
    history = transcript_history(str(transcript.path))
    assert history == [Prompt("u1"), Reply("m")]


def test_nags_after_3_messages_then_after_6_more(
    home: Path, transcript: Transcript
) -> None:
    transcript.human()
    nagged_at = []
    for count in range(1, 17):
        transcript.reply(SHORT)
        transcript.wake()
        if transcript.fire(home):
            nagged_at.append(count)
    assert nagged_at == [3, 9, 15]


@pytest.mark.parametrize("prompt", WAKE_PROMPTS)
@pytest.mark.parametrize("add_wake", [Transcript.wake, Transcript.queued_wake])
def test_wakes_that_submit_a_prompt_keep_the_cadence(
    home: Path,
    transcript: Transcript,
    prompt: str,
    add_wake: Callable[[Transcript, str], None],
) -> None:
    transcript.submit_human(home)
    nagged_at = []
    for count in range(1, 17):
        transcript.reply(SHORT)
        nags = [transcript.fire(home), transcript.submit(home, prompt)]
        add_wake(transcript, prompt)
        nags.append(transcript.fire(home))
        nagged_at += [count for nag in nags if nag]
    assert nagged_at == [3, 9, 15]


def test_wakes_with_an_unknown_start_keep_the_cadence(
    home: Path, transcript: Transcript
) -> None:
    transcript.submit_human(home)
    nagged_at = []
    for count in range(1, 17):
        transcript.reply(SHORT)
        nags = [transcript.fire(home), transcript.submit(home, "<unknown-wake>")]
        transcript.wake("<unknown-wake>")
        nags.append(transcript.fire(home))
        nagged_at += [count for nag in nags if nag]
    assert nagged_at == [3, 9, 15]


def test_a_wake_after_a_new_prompt_ignores_the_old_count(
    home: Path, transcript: Transcript
) -> None:
    transcript.submit_human(home)
    for _ in range(3):
        transcript.reply(SHORT)
        transcript.fire(home)
    transcript.submit_human(home)
    transcript.tool_call("tools")
    transcript.fire(home)
    assert transcript.submit(home, WAKE_PROMPTS[0]) is None


def test_a_human_prompt_after_wakes_restarts_the_cadence(
    home: Path, transcript: Transcript
) -> None:
    transcript.submit_human(home)
    for _ in range(5):
        transcript.reply(SHORT)
        transcript.fire(home)
        transcript.submit(home, WAKE_PROMPTS[0])
        transcript.wake()
    transcript.submit_human(home)
    for _ in range(2):
        transcript.reply(SHORT)
        assert transcript.fire(home) is None
    transcript.reply(SHORT)
    assert "3 messages in a row" in nag_text(transcript.fire(home))


def test_counts_messages_sent_before_the_user_wrote_again(
    home: Path, transcript: Transcript
) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.wake()
    transcript.reply(SHORT)
    transcript.wake()
    transcript.reply(SHORT)
    nag = transcript.submit_human(home)
    assert "3 messages in a row" in nag_text(nag)
    assert transcript.fire(home) is None


def test_a_user_message_starts_a_new_count(home: Path, transcript: Transcript) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.fire(home)
    transcript.human()
    transcript.reply(SHORT)
    assert transcript.fire(home) is None


def test_keeps_counting_after_the_prompt_leaves_the_transcript_tail(
    home: Path, transcript: Transcript
) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.fire(home)
    transcript.path.write_text("")
    transcript.reply(SHORT)
    transcript.wake()
    transcript.reply(SHORT)
    assert "3 messages in a row" in nag_text(transcript.fire(home))


def test_counts_replies_that_left_the_transcript_tail(
    home: Path, transcript: Transcript
) -> None:
    transcript.human()
    nagged_at = []
    for count in range(1, 10):
        transcript.reply(SHORT)
        if transcript.fire(home):
            nagged_at.append(count)
        transcript.path.write_text("")
    assert nagged_at == [3, 9]


def test_a_prompt_missing_from_the_tail_still_starts_a_new_count(
    home: Path, transcript: Transcript
) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.submit(home, "hi")
    transcript.path.write_text("")
    transcript.reply(SHORT)
    assert transcript.fire(home) is None


def test_a_prompt_larger_than_the_tail_starts_a_new_count(
    home: Path, transcript: Transcript
) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.fire(home)
    transcript.submit_human(home, "x" * (2 << 20))
    transcript.reply(SHORT)
    assert transcript.fire(home) is None


@pytest.mark.parametrize("submitted", [False, True])
def test_a_message_typed_mid_turn_starts_a_new_count(
    home: Path, transcript: Transcript, submitted: bool
) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.fire(home)
    if submitted:
        transcript.submit(home, "queued")
    transcript.queued_human()
    transcript.reply(SHORT)
    assert transcript.fire(home) is None


def test_a_message_drained_with_a_wake_starts_a_new_count(
    home: Path, transcript: Transcript
) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.fire(home)
    transcript.submit(home, WAKE_PROMPTS[0])
    transcript.queued_human()
    transcript.queued_wake()
    transcript.reply(SHORT)
    assert transcript.fire(home) is None


def test_skips_subagents(home: Path, transcript: Transcript) -> None:
    transcript.human()
    transcript.reply(SHORT)
    transcript.reply(SHORT)
    payload: JsonObject = {
        "hook_event_name": "PostToolBatch",
        "session_id": "s1",
        "agent_id": "a1",
        "transcript_path": str(transcript.path),
    }
    assert run_hook(home, payload) is None


def test_only_prompt_and_tool_batch_events_run_the_hook() -> None:
    run = plugin_hook_command("reply_nags.py")
    assert hook_commands("reply_nags.py") == {
        "UserPromptSubmit": [run],
        "PostToolBatch": [run],
    }
