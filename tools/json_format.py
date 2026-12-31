"""The repo's JSON layout: two-space indents, and a coordinate (an array of 2 or 3 numbers: a
square, a corner, an offset) or a row of a table on one line, since each is one value; any other
array has an item per line (Joseph, echo-house-sim PRs #14 and #17, and sim5e PR 6). `tox -e lint`
checks every JSON file with it, and code that writes JSON files uses dumps() so what it writes
passes.

    python3 -m tools.json_format FILE...           rewrite the files in this layout
    python3 -m tools.json_format --check FILE...   list the files not in this layout (fails if any)

With no FILE, it takes every JSON file under this folder, outside SKIPPED_FOLDERS.
"""

import json
import pathlib
import sys
import typing

type JsonValue = typing.Any

WIDTH = 100

# Folders that hold no JSON of the repo's own: git's and the installed tools'.
SKIPPED_FOLDERS = {".git", ".tox", ".venv", ".pytest_cache"}


def is_numbers(value: JsonValue) -> bool:
    """True for a list of only numbers (null and true/false count as numbers here)."""
    return isinstance(value, list) and all(
        item is None or isinstance(item, (int, float)) for item in value
    )


def is_coordinate(value: list[JsonValue]) -> bool:
    """True for a list of 2 or 3 numbers."""
    return len(value) in (2, 3) and is_numbers(value)


def is_table(value: dict[str, JsonValue]) -> bool:
    """True for a table, like a class's spell slots by level: two or more rows, each a list of
    only numbers, all the same length."""
    rows = list(value.values())
    return (
        len(rows) >= 2
        and all(is_numbers(row) for row in rows)
        and len({len(row) for row in rows}) == 1
    )


def layout(value: JsonValue, indent: int, used: int, is_row: bool = False) -> str:
    """value as text in the repo's layout.

    Arguments:
        value: the JSON value to lay out.
        indent: how many spaces its closing bracket goes in by.
        used: how much of its first line comes before it, to tell whether it fits on one line.
        is_row: True when value is a row of a table, so it goes on one line like a coordinate.
    """
    pad = " " * (indent + 2)
    if isinstance(value, dict) and value:
        in_table = is_table(value)
        items = []
        for key, item in value.items():
            head = pad + json.dumps(key, ensure_ascii=False) + ": "
            items.append(head + layout(item, indent + 2, len(head), in_table))
        return "{\n" + ",\n".join(items) + "\n" + " " * indent + "}"
    if isinstance(value, list) and value:
        if is_row or is_coordinate(value):
            one_line = "[" + ", ".join(json.dumps(item) for item in value) + "]"
            if used + len(one_line) + 1 <= WIDTH:   # +1 for a comma after it
                return one_line
        items = [pad + layout(item, indent + 2, len(pad)) for item in value]
        return "[\n" + ",\n".join(items) + "\n" + " " * indent + "]"
    return json.dumps(value, ensure_ascii=False)


def dumps(value: JsonValue) -> str:
    """value as JSON text in the repo's layout, ending in a newline."""
    return layout(value, 0, 0) + "\n"


def json_files(root: pathlib.Path) -> list[pathlib.Path]:
    """Every JSON file under root, in path order, outside the folders in SKIPPED_FOLDERS."""
    found = []
    for path in sorted(root.rglob("*.json")):
        if not SKIPPED_FOLDERS.intersection(path.relative_to(root).parts):
            found.append(path)
    return found


def main(arguments: list[str]) -> int:
    """Rewrite the files, or with --check list the ones not in the layout. Returns the exit code."""
    check = "--check" in arguments
    files = [argument for argument in arguments if argument != "--check"]
    if not files:
        files = [str(path) for path in json_files(pathlib.Path("."))]
    status = 0
    for path in files:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        wanted = dumps(json.loads(text))
        if text == wanted:
            continue
        if check:
            print(f"{path}: not in the repo's JSON layout (python3 -m tools.json_format {path})")
            status = 1
        else:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(wanted)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
