"""Tests of base/lib/generated.py and the tools that run it (tools/generated.py,
tools/check_datafiles.py): writing the schema each class is made from, building a class for each
data file, emptying the folder before each build, and checking that the classes are up to date.
Each test builds into its own folder, from small files it writes itself."""

import collections.abc
import json
import pathlib
import sys

import pytest

import base.lib.datafiles
import base.lib.generated
import tools.check_datafiles
import tools.generated

pytestmark = [pytest.mark.generated]

FOLDERS = ("base/datafiles",)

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


def write_files(folder: pathlib.Path, files: collections.abc.Mapping[str, object]) -> None:
    """Write each file, by its path, into folder."""
    for name, values in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values), encoding="utf-8")


def generated_text(root: pathlib.Path, name: str) -> str:
    """The module generated for the data file at name."""
    return (root / "generated" / name).with_suffix(".py").read_text(encoding="utf-8")


def test_data_file_names_leave_out_schema_files(tmp_path: pathlib.Path) -> None:
    """Only data files become classes; schema files are read through them."""
    write_files(tmp_path, FILES)
    assert base.lib.generated.data_file_names(tmp_path, FOLDERS) == [
        "base/datafiles/classes/sorcerer.json",
        "base/datafiles/mixins/level.json",
        "base/datafiles/mixins/proficiencies.json",
        "base/datafiles/mixins/simple_weapons.json",
    ]


@pytest.mark.parametrize(
    ("target", "written_at", "expected"),
    [
        ("base/datafiles/mixins/level.json", "base/datafiles/classes/sorcerer.json",
         "../mixins/level.json"),
        ("base/datafiles/mixins/level.json", "base/datafiles/mixins/creature.json", "level.json"),
    ],
)
def test_reference_counts_from_the_generated_schemas_own_folder(
    target: str, written_at: str, expected: str
) -> None:
    """The tool reads a `$ref` relative to the schema it's in, so a path from the top folder is
    rewritten from there."""
    assert base.lib.generated.reference(target, written_at) == expected


def test_class_schema_names_the_parents_and_gives_each_field_its_default(
    tmp_path: pathlib.Path,
) -> None:
    """The level mixin's schema has its parent in `allOf`, the fields of the schema file it
    names, with their `$ref`s rewritten and the schema files they name noted, and its inherited
    field written again, each with the file's merged value as its default. It gives no hit die,
    so that field has no default."""
    write_files(tmp_path, FILES)
    found: set[str] = set()
    loader = base.lib.datafiles.Loader(tmp_path)
    schema = base.lib.generated.class_schema(loader, "base/datafiles/mixins/level.json", found)
    assert schema == {
        "title": "Level",
        "type": "object",
        "allOf": [{"$ref": "proficiencies.json"}],
        "properties": {
            "weapons": {"type": "array", "items": {"type": "string"}, "default": []},
            "hit_die": {"enum": [6, 8]},
            "spells": {
                "type": "array",
                "items": {"$ref": "../schemas/spell.json"},
                "default": [],
            },
        },
        "required": ["weapons", "hit_die", "spells"],
    }
    assert found == {"base/datafiles/schemas/spell.json"}


def test_class_schema_of_a_file_with_no_fields_of_its_own_gives_its_parents_fields_defaults(
    tmp_path: pathlib.Path,
) -> None:
    """The sorcerer's file names no schema, so its class writes again only the fields it gives
    values for, through its parents, with those values as their defaults."""
    write_files(tmp_path, FILES)
    loader = base.lib.datafiles.Loader(tmp_path)
    schema = base.lib.generated.class_schema(loader, "base/datafiles/classes/sorcerer.json", set())
    assert schema["allOf"] == [
        {"$ref": "../mixins/level.json"},
        {"$ref": "../mixins/simple_weapons.json"},
    ]
    fields = base.lib.datafiles.as_object(schema["properties"], "properties")
    defaults = {
        key: base.lib.datafiles.as_object(field, key)["default"] for key, field in fields.items()
    }
    assert defaults == {
        "weapons": ["club"],
        "hit_die": 6,
        "spells": [],
    }


def test_class_schema_gives_a_stack_no_default(tmp_path: pathlib.Path) -> None:
    """A field holding objects that inherit is written again with no default, so it's given
    when the object is made, by base.lib.datafiles.build."""
    write_files(
        tmp_path,
        {
            **FILES,
            "base/datafiles/schemas/character.json": {
                "type": "object",
                "required": ["levels"],
                "properties": {"levels": {"type": "array"}},
            },
            "iver.json": {
                "schema": ["base/datafiles/schemas/character.json"],
                "levels": [{"inherits": ["base/datafiles/classes/sorcerer.json"]}],
            },
        },
    )
    loader = base.lib.datafiles.Loader(tmp_path)
    schema = base.lib.generated.class_schema(loader, "iver.json", set())
    assert schema["properties"] == {"levels": {"type": "array"}}
    assert schema["required"] == ["levels"]


def test_class_schema_points_at_an_object_field_in_its_schema_file(tmp_path: pathlib.Path) -> None:
    """A field that is an object with fields of its own is a `$ref` into its schema file, so
    every class that writes it again shares one class for it."""
    write_files(
        tmp_path,
        {
            "base/datafiles/schemas/creature.json": {
                "type": "object",
                "properties": {
                    "scores": {"type": "object", "properties": {"strength": {"type": "integer"}}}
                },
            },
            "goblin.json": {
                "schema": ["base/datafiles/schemas/creature.json"],
                "scores": {"strength": 8},
            },
        },
    )
    found: set[str] = set()
    loader = base.lib.datafiles.Loader(tmp_path)
    schema = base.lib.generated.class_schema(loader, "goblin.json", found)
    assert schema["properties"] == {
        "scores": {
            "$ref": "base/datafiles/schemas/creature.json#/properties/scores",
            "default": {"strength": 8},
        }
    }
    assert found == {"base/datafiles/schemas/creature.json"}


def test_build_makes_each_files_class_with_its_parents_as_bases(tmp_path: pathlib.Path) -> None:
    """The sorcerer's class inherits Level and SimpleWeapons and gives their fields its own
    defaults; Level, an abstract file's class, has abc.ABC as a base and an abstract __init__,
    and declares its fields."""
    write_files(tmp_path, FILES)
    base.lib.generated.build(tmp_path, FOLDERS)
    sorcerer = generated_text(tmp_path, "base/datafiles/classes/sorcerer.json")
    assert "class Sorcerer(Level, SimpleWeapons):\n" in sorcerer
    assert "    weapons: Sequence[str] = field(default_factory=lambda: ['club'])\n" in sorcerer
    assert "    hit_die: Literal[6, 8] = 6\n" in sorcerer
    level = generated_text(tmp_path, "base/datafiles/mixins/level.json")
    assert "@dataclass(frozen=True, kw_only=True)\nclass Level(Proficiencies, ABC):\n" in level
    assert "    hit_die: Literal[6, 8]\n" in level
    assert "    spells: Sequence[" in level
    assert "    @abstractmethod\n    def __init__(self) -> None:\n" in level
    assert (tmp_path / "generated/__init__.py").exists()


def test_build_takes_away_classes_from_files_that_are_gone(tmp_path: pathlib.Path) -> None:
    """A module left from an old data file doesn't survive the next build."""
    write_files(tmp_path, FILES)
    (tmp_path / "generated/base").mkdir(parents=True)
    (tmp_path / "generated/base/old_file.py").write_text("", encoding="utf-8")
    base.lib.generated.build(tmp_path, FOLDERS)
    assert not (tmp_path / "generated/base/old_file.py").exists()


def test_classes_are_current_until_a_data_file_changes(tmp_path: pathlib.Path) -> None:
    """Right after a build the classes are current; once a file changes, the start-up check
    refuses them, saying how to rebuild."""
    write_files(tmp_path, FILES)
    base.lib.generated.build(tmp_path, FOLDERS)
    base.lib.generated.check_current(tmp_path, FOLDERS)
    write_files(tmp_path, {"base/datafiles/classes/sorcerer.json": {"hit_die": 8}})
    assert not base.lib.generated.is_current(tmp_path, FOLDERS)
    with pytest.raises(base.lib.datafiles.DataFileError, match="tools.generated build"):
        base.lib.generated.check_current(tmp_path, FOLDERS)


@pytest.mark.parametrize(
    ("arguments", "status", "left"), [(["clean"], 0, False), (["build"], 0, True), ([], 2, True)]
)
def test_main_cleans_or_builds_as_asked(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    status: int,
    left: bool,
) -> None:
    """clean leaves no generated folder, build leaves one, and anything else is refused, changing
    nothing."""
    write_files(tmp_path, FILES)
    base.lib.generated.build(tmp_path, FOLDERS)
    monkeypatch.chdir(tmp_path)
    assert tools.generated.main(arguments) == status
    assert (tmp_path / "generated/__init__.py").exists() is left


def use_classes_built_in(folder: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Build the classes for the files in folder, and import `generated` from there for the rest
    of the test, rather than the repo's own."""
    base.lib.generated.build(folder, FOLDERS)
    monkeypatch.syspath_prepend(str(folder))
    for module in [name for name in sys.modules if name.split(".")[0] == "generated"]:
        monkeypatch.delitem(sys.modules, module)


def test_check_datafiles_lists_every_file_that_fails(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The level mixin passes without the hit die it leaves to its children; a sorcerer with a
    hit die the schema doesn't allow fails, naming the file and the field."""
    write_files(tmp_path, FILES)
    use_classes_built_in(tmp_path, monkeypatch)
    assert not tools.check_datafiles.problems(tmp_path, FOLDERS)
    write_files(
        tmp_path,
        {"base/datafiles/classes/sorcerer.json": {**FILES["base/datafiles/classes/sorcerer.json"],
                                                  "hit_die": 7}},
    )
    found = tools.check_datafiles.problems(tmp_path, FOLDERS)
    assert len(found) == 1
    assert found[0].startswith("base/datafiles/classes/sorcerer.json/hit_die: 7 is not one of")


@pytest.mark.parametrize(("hit_die", "status"), [(6, 0), (7, 1)])
def test_check_datafiles_main_fails_only_when_a_file_does(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, hit_die: int, status: int
) -> None:
    """The lint step's exit code: 0 when every file passes, 1 when any fails."""
    write_files(tmp_path, FILES)
    use_classes_built_in(tmp_path, monkeypatch)
    write_files(
        tmp_path,
        {"base/datafiles/classes/sorcerer.json": {**FILES["base/datafiles/classes/sorcerer.json"],
                                                  "hit_die": hit_die}},
    )
    monkeypatch.chdir(tmp_path)
    assert tools.check_datafiles.main() == status


def test_check_datafiles_makes_each_file_so_an_abstract_parent_fails(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An object inheriting the abstract level mixin passes the schemas, but can't be made, so
    lint names it with what to do."""
    write_files(
        tmp_path,
        {
            **FILES,
            "base/datafiles/schemas/stack.json": {
                "properties": {"levels": {"items": {"$ref": "base/datafiles/mixins/level.json"}}}
            },
            "base/datafiles/iver.json": {
                "schema": ["base/datafiles/schemas/stack.json"],
                "levels": [{"inherits": ["base/datafiles/mixins/level.json"], "hit_die": 6}],
            },
        },
    )
    use_classes_built_in(tmp_path, monkeypatch)
    found = tools.check_datafiles.problems(tmp_path, FOLDERS)
    assert found == [
        "base/datafiles/iver.json/levels/0: base/datafiles/mixins/level.json is abstract, so "
        "nothing can be made of it alone; inherit a file that inherits it, such as "
        "base/datafiles/default_monsters/goblin.json"
    ]


def test_empty_takes_the_folder_away_and_is_fine_when_it_isnt_there(
    tmp_path: pathlib.Path,
) -> None:
    (tmp_path / "generated/base").mkdir(parents=True)
    base.lib.generated.empty(tmp_path)
    assert not (tmp_path / "generated").exists()
    base.lib.generated.empty(tmp_path)


def test_file_names_lists_every_json_file_by_its_path_in_order(tmp_path: pathlib.Path) -> None:
    """Schema files too, which fingerprint counts."""
    write_files(tmp_path, {"base/datafiles/b.json": {}, "base/datafiles/schemas/a.json": {}})
    assert base.lib.generated.file_names(tmp_path, FOLDERS) == [
        "base/datafiles/b.json",
        "base/datafiles/schemas/a.json",
    ]


def test_fingerprint_changes_with_a_file(tmp_path: pathlib.Path) -> None:
    write_files(tmp_path, FILES)
    before = base.lib.generated.fingerprint(tmp_path, FOLDERS)
    assert base.lib.generated.fingerprint(tmp_path, FOLDERS) == before
    write_files(tmp_path, {"base/datafiles/classes/sorcerer.json": {"hit_die": 8}})
    assert base.lib.generated.fingerprint(tmp_path, FOLDERS) != before


def test_with_references_rewrites_each_ref_and_notes_the_schema_files() -> None:
    """A `$ref` to a data file is rewritten but not noted, since its schema is written anyway."""
    found: set[str] = set()
    value: base.lib.datafiles.JsonValue = {
        "items": {"$ref": "base/datafiles/schemas/spell.json"},
        "anyOf": [{"$ref": "base/datafiles/mixins/level.json"}],
    }
    result = base.lib.generated.with_references(value, "base/datafiles/classes/x.json", found)
    assert result == {
        "items": {"$ref": "../schemas/spell.json"},
        "anyOf": [{"$ref": "../mixins/level.json"}],
    }
    assert found == {"base/datafiles/schemas/spell.json"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([{"inherits": ["a.json"]}], True),
        ({"slot": {"inherits": ["a.json"]}}, True),
        ([{"name": "a"}], False),
        (3, False),
    ],
)
def test_holds_inheriting_looks_at_every_depth(
    value: base.lib.datafiles.JsonValue, expected: bool
) -> None:
    """An object that inherits, in a list or inside another object, counts."""
    assert base.lib.generated.holds_inheriting(value) is expected


def test_write_schemas_writes_each_class_schema_and_marks_the_abstract_ones(
    tmp_path: pathlib.Path,
) -> None:
    """Each data file's class schema goes in at its own path, with the schema files its fields
    name, and the abstract files are marked by their schema's path."""
    write_files(tmp_path, FILES)
    into = tmp_path / "schemas_out"
    abstract = base.lib.generated.write_schemas(tmp_path, FOLDERS, into)
    assert abstract == {
        "base/datafiles/mixins/level.json#": {"abstract": True},
        "base/datafiles/mixins/proficiencies.json#": {"abstract": True},
        "base/datafiles/mixins/simple_weapons.json#": {"abstract": True},
    }
    assert (into / "base/datafiles/classes/sorcerer.json").exists()
    assert (into / "base/datafiles/schemas/spell.json").exists()


def test_write_json_makes_its_folders(tmp_path: pathlib.Path) -> None:
    base.lib.generated.write_json(tmp_path / "a/b/c.json", {"x": [1]})
    assert json.loads((tmp_path / "a/b/c.json").read_text(encoding="utf-8")) == {"x": [1]}
