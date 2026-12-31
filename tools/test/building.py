"""Builders the tools' tests share: a few small data files to build classes from, and building
them in a test's own folder."""

import pathlib
import sys

import pytest

import tools.generated

FOLDERS = ("base/datafiles",)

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


def use_classes_built_in(folder: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Build the classes for the data files in folder, and have `generated` imported from there
    for the rest of the test, rather than the repo's own.

    Arguments:
        folder: the test's own folder, holding its data files.
        monkeypatch: the test's, which puts sys.path and sys.modules back afterwards.
    """
    tools.generated.build(folder, FOLDERS)
    monkeypatch.syspath_prepend(str(folder))
    for module in [name for name in sys.modules if name.split(".")[0] == "generated"]:
        monkeypatch.delitem(sys.modules, module)
