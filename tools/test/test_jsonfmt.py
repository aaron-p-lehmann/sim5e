"""Tests of tools/jsonfmt.py, the repo's JSON layout."""

import pathlib

import pytest

import tools.jsonfmt

pytestmark = [pytest.mark.json]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([4, 6], True),
        ([4.5, 6, 2], True),
        ([None, True], True),
        ([4], False),
        ([1, 2, 3, 4], False),
        (["a", "b"], False),
    ],
)
def test_a_coordinate_is_two_or_three_numbers(
    value: list[tools.jsonfmt.JsonValue], expected: bool
) -> None:
    """null and true/false count as numbers; any other item, or another length, doesn't."""
    assert tools.jsonfmt._is_coordinate(value) is expected   # pylint: disable=protected-access


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({}, "{}\n"),
        ([], "[]\n"),
        ("text", '"text"\n'),
        ({"at": [4.5, 6]}, '{\n  "at": [4.5, 6]\n}\n'),
        ({"names": ["a", "b"]}, '{\n  "names": [\n    "a",\n    "b"\n  ]\n}\n'),
        ({"outer": {"inner": 1}}, '{\n  "outer": {\n    "inner": 1\n  }\n}\n'),
    ],
)
def test_dumps_writes_the_repo_layout(value: tools.jsonfmt.JsonValue, expected: str) -> None:
    """Two-space indents, a coordinate on one line, an item per line in any other array."""
    assert tools.jsonfmt.dumps(value) == expected


def test_a_coordinate_too_long_for_the_line_gets_an_item_per_line() -> None:
    key = "k" * 90
    text = tools.jsonfmt.dumps({key: [1.25, 2.25]})
    assert text == '{\n  "' + key + '": [\n    1.25,\n    2.25\n  ]\n}\n'


def test_check_lists_a_file_out_of_layout_and_fails(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"at": [1,\n 2]}', encoding="utf-8")
    assert tools.jsonfmt.main(["--check", str(path)]) == 1
    assert str(path) in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == '{"at": [1,\n 2]}'


def test_check_passes_a_file_in_layout(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "good.json"
    path.write_text('{\n  "at": [1, 2]\n}\n', encoding="utf-8")
    assert tools.jsonfmt.main(["--check", str(path)]) == 0


def test_without_check_the_file_is_rewritten(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"at": [1,\n 2]}', encoding="utf-8")
    assert tools.jsonfmt.main([str(path)]) == 0
    assert path.read_text(encoding="utf-8") == '{\n  "at": [1, 2]\n}\n'
