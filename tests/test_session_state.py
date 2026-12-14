import json
from pathlib import Path
from typing import NamedTuple

from json_values import JsonObject, JsonValue
from session_state import read_record, write_record


class Drawing(NamedTuple):
    width: int = 0
    marks: tuple[int, ...] = ()


def stored_drawing(path: Path, stored: JsonValue) -> Drawing:
    path.write_text(json.dumps(stored))
    with path.open() as state_file:
        return read_record(state_file, Drawing())


def test_reads_back_what_it_wrote(tmp_path: Path) -> None:
    drawing = Drawing(3, (1, 2))
    with (tmp_path / "state").open("w+") as state_file:
        write_record(state_file, drawing)
        assert read_record(state_file, Drawing()) == drawing


def test_a_mismatched_file_reads_as_the_empty_record(tmp_path: Path) -> None:
    stored: JsonObject = {"width": "three", "marks": []}
    assert stored_drawing(tmp_path / "state", stored) == Drawing()


def test_an_older_record_without_a_defaulted_field_reads_back(tmp_path: Path) -> None:
    stored: JsonObject = {"marks": [1]}
    assert stored_drawing(tmp_path / "state", stored) == Drawing(marks=(1,))
