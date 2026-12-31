"""Tests of tools/json_format.py, the repo's JSON layout."""

import pathlib

import pytest

import tools.json_format

pytestmark = [pytest.mark.json]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([4, 6], True),
        ([4.5, 6, 2], True),
        ([None, True], True),
        ([4], True),
        ([4, 3, 3, 3, 2, 1, 1, 1, 1], True),
        (["a", "b"], False),
        ([1, "b"], False),
        ([[1, 2]], False),
    ],
)
def test_an_array_of_only_numbers_is_one_value(
    value: list[tools.json_format.JsonValue], expected: bool
) -> None:
    """null and true/false count as numbers; any other item doesn't."""
    assert tools.json_format.is_one_value(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({}, "{}\n"),
        ([], "[]\n"),
        ("text", '"text"\n'),
        ({"at": [4.5, 6]}, '{\n  "at": [4.5, 6]\n}\n'),
        ({"slots": [4, 3, 3, 3, 2]}, '{\n  "slots": [4, 3, 3, 3, 2]\n}\n'),
        ({"names": ["a", "b"]}, '{\n  "names": [\n    "a",\n    "b"\n  ]\n}\n'),
        ({"outer": {"inner": 1}}, '{\n  "outer": {\n    "inner": 1\n  }\n}\n'),
    ],
)
def test_dumps_writes_the_repo_layout(value: tools.json_format.JsonValue, expected: str) -> None:
    """Two-space indents, an array of numbers on one line, an item per line in any other array."""
    assert tools.json_format.dumps(value) == expected


def test_an_array_of_numbers_too_long_for_the_line_gets_an_item_per_line() -> None:
    key = "k" * 90
    text = tools.json_format.dumps({key: [1.25, 2.25]})
    assert text == '{\n  "' + key + '": [\n    1.25,\n    2.25\n  ]\n}\n'


def test_check_lists_a_file_out_of_layout_and_fails(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"at": [1,\n 2]}', encoding="utf-8")
    assert tools.json_format.main(["--check", str(path)]) == 1
    assert str(path) in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == '{"at": [1,\n 2]}'


def test_check_passes_a_file_in_layout(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "good.json"
    path.write_text('{\n  "at": [1, 2]\n}\n', encoding="utf-8")
    assert tools.json_format.main(["--check", str(path)]) == 0


def test_without_check_the_file_is_rewritten(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"at": [1,\n 2]}', encoding="utf-8")
    assert tools.json_format.main([str(path)]) == 0
    assert path.read_text(encoding="utf-8") == '{\n  "at": [1, 2]\n}\n'


def test_json_files_skips_the_installed_tools_folders(tmp_path: pathlib.Path) -> None:
    names = ["top.json", "base/datafiles/unit.json", ".tox/checks/tool.json", ".venv/lib/tool.json"]
    for name in names + ["notes.txt"]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n", encoding="utf-8")
    assert tools.json_format.json_files(tmp_path) == [
        tmp_path / "base/datafiles/unit.json",
        tmp_path / "top.json",
    ]


def test_check_with_no_files_checks_every_json_file_here(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "good.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "bad.json").write_text("{ }", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert tools.json_format.main(["--check"]) == 1
    assert capsys.readouterr().out.startswith("bad.json: not in the repo's JSON layout")
