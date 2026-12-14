#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# [tool.ty.environment]
# root = ["."]
# ///

import sys
from collections.abc import Sequence
from typing import NamedTuple

from harnesses import Harness, harness_parser
from hook_io import (
    HookEvent,
    event_name_of,
    hook_event_of,
    is_subagent,
    read_payload,
    run_hook,
    session_id_of,
    write_context,
)
from json_values import JsonObject
from plugin_paths import PLUGIN_ROOT
from rules_copy import SESSION_START_PREAMBLE, Rules, full_copy_messages, rules_at
from rules_receipts import has_received, note_received

from agents import ALL_SECTIONS, rule_sections_for

RULES_PATH = str(PLUGIN_ROOT / "INSTRUCTIONS.md")
REMINDER_PARTS = 4
START_EVENTS = frozenset({HookEvent.SESSION_START, HookEvent.SUBAGENT_START})


class Options(NamedTuple):
    part: int
    harness: Harness


def message_for_part(part: int, messages: Sequence[str]) -> str | None:
    return messages[part - 1] if part <= len(messages) else None


def is_resume(payload: JsonObject) -> bool:
    return payload.get("source") == "resume"


def session_start_reminder(
    rules: Rules, event: HookEvent, payload: JsonObject, options: Options
) -> str | None:
    for_subagent = is_subagent(payload) or event == HookEvent.SUBAGENT_START
    session_id = session_id_of(payload)
    sections = (
        rule_sections_for(payload.get("agent_type")) if for_subagent else ALL_SECTIONS
    )
    if not sections:
        return None
    messages = full_copy_messages(
        rules, SESSION_START_PREAMBLE, ALL_SECTIONS - sections
    )
    if len(messages) > REMINDER_PARTS:
        print(
            f"reminder: rules need {len(messages)} parts, over {REMINDER_PARTS}",
            file=sys.stderr,
        )
        return None
    if options.part == 1 and session_id and not (for_subagent or is_resume(payload)):
        note_received(session_id, rules.digest)
    return message_for_part(options.part, messages)


def resumes_with_same_rules(
    rules: Rules, event: HookEvent, payload: JsonObject
) -> bool:
    session_id = session_id_of(payload)
    return (
        event == HookEvent.SESSION_START
        and not is_subagent(payload)
        and is_resume(payload)
        and session_id is not None
        and has_received(session_id, rules.digest)
    )


def reminder_for(event: HookEvent, payload: JsonObject, options: Options) -> str | None:
    if event not in START_EVENTS:
        return None
    rules = rules_at(RULES_PATH, options.harness.model_names)
    if resumes_with_same_rules(rules, event, payload):
        return None
    return session_start_reminder(rules, event, payload, options)


def parsed_options(argv: Sequence[str]) -> Options:
    parser = harness_parser()
    parser.add_argument("part", type=int, choices=range(1, REMINDER_PARTS + 1))
    arguments = parser.parse_args(argv)
    return Options(arguments.part, arguments.harness)


def main() -> None:
    options = parsed_options(sys.argv[1:])
    payload = read_payload()
    event = hook_event_of(payload)
    if event is None:
        return
    reminder = reminder_for(event, payload, options)
    if reminder:
        write_context(event_name_of(payload), reminder, options.harness.output_shape)


if __name__ == "__main__":
    run_hook(main)
