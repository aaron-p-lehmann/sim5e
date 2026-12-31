"""Builders the tools' tests share: a few small data files to build classes from, and building
them in a test's own folder."""

import pathlib
import sys

import pytest

import base.lib.generated
import tools.generated

FOLDERS = ("base/datafiles",)

# The repo this test code is in, whose build files a test's own folder borrows.
REPO = pathlib.Path(__file__).resolve().parents[2]

# A level mixin, which inherits a proficiencies mixin and names a level schema, a simple-weapons
# mixin that also inherits proficiencies, and a sorcerer that inherits both.
FILES: dict[str, dict[str, object]] = {
    "base/datafiles/schemas/level.json": {
        "type": "object",
        "required": ["hit_die", "spells"],
        "properties": {
            "hit_die": {"enum": [6, 8]},
            "spells": {"type": "array", "items": {"$ref": "base/datafiles/schemas/spell.json"}},
        },
    },
    "base/datafiles/schemas/spell.json": {
        "type": "object",
        "required": ["name"],
        "properties": {"name": {"type": "string"}},
    },
    "base/datafiles/schemas/proficiencies.json": {
        "type": "object",
        "required": ["weapons"],
        "properties": {"weapons": {"type": "array", "items": {"type": "string"}}},
    },
    "base/datafiles/mixins/proficiencies.json": {
        "abstract": True,
        "schema": ["base/datafiles/schemas/proficiencies.json"],
        "weapons": [],
    },
    "base/datafiles/mixins/level.json": {
        "abstract": True,
        "inherits": ["base/datafiles/mixins/proficiencies.json"],
        "schema": ["base/datafiles/schemas/level.json"],
        "spells": [],
    },
    "base/datafiles/mixins/simple_weapons.json": {
        "abstract": True,
        "inherits": ["base/datafiles/mixins/proficiencies.json"],
        "weapons": ["club"],
    },
    "base/datafiles/classes/sorcerer.json": {
        "inherits": [
            "base/datafiles/mixins/level.json",
            "base/datafiles/mixins/simple_weapons.json",
        ],
        "hit_die": 6,
    },
}


def build_in(folder: pathlib.Path) -> None:
    """Build the classes for the data files in folder, once it has copies of the repo's build
    files, since the build fingerprints those from the folder it builds in."""
    copies = {
        name: (REPO / name).read_text(encoding="utf-8")
        for name in base.lib.generated.build_file_names(REPO)
    }
    for name, text in copies.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    tools.generated.build(folder, FOLDERS)


def use_classes_built_in(folder: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Build the classes for the data files in folder, and have `generated` imported from there
    for the rest of the test, rather than the repo's own.

    Arguments:
        folder: the test's own folder, holding its data files.
        monkeypatch: the test's, which puts sys.path and sys.modules back afterwards.
    """
    build_in(folder)
    monkeypatch.syspath_prepend(str(folder))
    for module in [name for name in sys.modules if name.split(".")[0] == "generated"]:
        monkeypatch.delitem(sys.modules, module)
