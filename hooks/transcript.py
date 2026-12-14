import io
import os
from collections.abc import Iterable, Iterator
from typing import NamedTuple

from json_values import JsonObject, dict_or_empty, json_object

type TranscriptPath = str | os.PathLike[str]

TRANSCRIPT_TAIL_BYTES = 1 << 20


class TranscriptPart(NamedTuple):
    start: int
    lines: bytes

    @property
    def end(self) -> int:
        return self.start + len(self.lines)


def is_conversation_turn(entry: JsonObject) -> bool:
    return (
        not entry.get("isSidechain")
        and dict_or_empty(entry.get("message")).get("model") != "<synthetic>"
    )


def transcript_tail_lines(transcript_path: TranscriptPath) -> list[bytes]:
    with open(transcript_path, "rb") as transcript:
        transcript.seek(0, os.SEEK_END)
        start = max(0, transcript.tell() - TRANSCRIPT_TAIL_BYTES)
        transcript.seek(start)
        lines = transcript.read().split(b"\n")
    return lines if start == 0 else lines[1:]


def bytes_from(transcript_path: TranscriptPath, offset: int) -> tuple[int, bytes]:
    with open(transcript_path, "rb") as transcript:
        size = transcript.seek(0, os.SEEK_END)
        start = offset if offset <= size else 0
        transcript.seek(start)
        return start, transcript.read()


def complete_lines(data: bytes) -> bytes:
    return data[: data.rfind(b"\n") + 1]


def transcript_part_from(
    transcript_path: TranscriptPath, offset: int
) -> TranscriptPart:
    try:
        start, data = bytes_from(transcript_path, offset)
    except OSError:
        return TranscriptPart(offset, b"")
    return TranscriptPart(start, complete_lines(data))


def entries_in(lines: Iterable[bytes]) -> Iterator[JsonObject]:
    for line in lines:
        entry = json_object(line)
        if entry is not None:
            yield entry


def tail_entries(transcript_path: TranscriptPath) -> Iterator[JsonObject]:
    try:
        lines = transcript_tail_lines(transcript_path)
    except OSError:
        return
    yield from entries_in(lines)


def positioned_entries(part: TranscriptPart) -> Iterator[tuple[int, JsonObject]]:
    position = part.start
    for line in io.BytesIO(part.lines):
        entry = json_object(line)
        if entry is not None:
            yield position, entry
        position += len(line)
