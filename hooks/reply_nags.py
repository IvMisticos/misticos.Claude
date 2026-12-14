#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# [tool.ty.environment]
# root = ["."]
# ///

import copy
import uuid
from collections.abc import Sequence
from typing import NamedTuple

from hook_io import (
    HookEvent,
    event_name_of,
    hook_event_of,
    is_subagent,
    read_payload,
    run_hook,
    session_id_of,
    transcript_path_of,
    write_context,
)
from json_values import JsonObject, JsonValue
from plugin_paths import DATA_ROOT
from reply_history import (
    Prompt,
    Reply,
    Window,
    transcript_history,
    window_under_review,
)
from session_state import locked_session_file, read_record, write_record

FIRST_NAG_AT_MESSAGES = 3
MESSAGES_BETWEEN_NAGS = 6
STATE_DIR = DATA_ROOT / "reply-nags"
REPEATED_UPDATES = (
    "You sent {count} messages in a row with no user message in between. "
    "Send no progress updates unless the user asked for them or something needs "
    "their decision."
)
PROMPT_EVENTS = frozenset(
    {HookEvent.USER_PROMPT_SUBMIT, HookEvent.BEFORE_SUBMIT_PROMPT}
)
WAKE_PROMPT_STARTS = (
    "<task-notification>",
    "<agent-message",
    "Another Claude session sent a message",
)
NAG_EVENTS = frozenset(
    {HookEvent.USER_PROMPT_SUBMIT, HookEvent.POST_TOOL_BATCH, HookEvent.POST_TOOL_USE}
)


class NagMemory(NamedTuple):
    seen_reply: str = ""
    window: str = ""
    window_replies: int = 0
    nagged_at: int = 0
    submitted_prompt: str = ""


def unseen_replies(replies: list[Reply], seen_reply: str) -> list[Reply]:
    ids = [reply.id for reply in replies]
    if seen_reply not in ids:
        return replies
    return replies[ids.index(seen_reply) + 1 :]


def remembered_window(memory: NagMemory) -> Window:
    if memory.submitted_prompt:
        return Window(memory.submitted_prompt, 0)
    return Window(memory.window, memory.window_replies)


def repeated_updates_nag(
    history: Sequence[Prompt | Reply], memory: NagMemory, unseen: list[Reply]
) -> tuple[str, NagMemory]:
    window = window_under_review(history, remembered_window(memory), len(unseen))
    if window is None:
        return "", memory
    nagged_at = memory.nagged_at if memory.window == window.prompt_id else 0
    due_at = nagged_at + MESSAGES_BETWEEN_NAGS if nagged_at else FIRST_NAG_AT_MESSAGES
    count = window.reply_count
    memory = copy.replace(
        memory, window=window.prompt_id, window_replies=count, submitted_prompt=""
    )
    if count < due_at:
        return "", copy.replace(memory, nagged_at=nagged_at)
    return REPEATED_UPDATES.format(count=count), copy.replace(memory, nagged_at=count)


def due_nags(
    history: Sequence[Prompt | Reply], memory: NagMemory
) -> tuple[str, NagMemory]:
    replies = [item for item in history if isinstance(item, Reply)]
    unseen = unseen_replies(replies, memory.seen_reply)
    nag, memory = repeated_updates_nag(history, memory, unseen)
    if replies:
        memory = copy.replace(memory, seen_reply=replies[-1].id)
    return nag, memory


def nags_from_transcript(
    event: HookEvent, payload: JsonObject, memory: NagMemory
) -> tuple[list[str], NagMemory]:
    if event not in NAG_EVENTS:
        return [], memory
    transcript_path = transcript_path_of(payload)
    history = transcript_history(transcript_path) if transcript_path else []
    nag, memory = due_nags(history, memory)
    if event in PROMPT_EVENTS and not is_wake_prompt(payload.get("prompt")):
        memory = copy.replace(memory, submitted_prompt=submitted_prompt_id(payload))
    return [nag] if nag else [], memory


def submitted_prompt_id(payload: JsonObject) -> str:
    prompt_id = payload.get("prompt_id")
    if isinstance(prompt_id, str) and prompt_id:
        return prompt_id
    return f"submitted-{uuid.uuid4()}"


def is_wake_prompt(prompt: JsonValue) -> bool:
    return isinstance(prompt, str) and prompt.lstrip().startswith(WAKE_PROMPT_STARTS)


def main() -> None:
    payload = read_payload()
    event = hook_event_of(payload)
    session_id = session_id_of(payload)
    if not (event and session_id) or is_subagent(payload):
        return
    with locked_session_file(STATE_DIR, session_id) as state_file:
        memory = read_record(state_file, NagMemory())
        nags, memory = nags_from_transcript(event, payload, memory)
        write_record(state_file, memory)
    if nags:
        write_context(event_name_of(payload), " ".join(nags))


if __name__ == "__main__":
    run_hook(main)
