"""Tests of tools/generated.py: writing the schema each class is made from, building a class for
each data file, emptying the folder before each build, and the command tox runs. Each test builds
into its own folder, from small files it writes itself."""

import inspect
import json
import pathlib

import pytest

import base.lib.datafiles.loader
import base.lib.datafiles.objects
import base.lib.datafiles.values
import base.lib.generated
import base.test.building
import tools.generated
import tools.test.building

type JsonValue = base.lib.datafiles.values.JsonValue

pytestmark = [pytest.mark.generated]

FILES = tools.test.building.FILES
FOLDERS = tools.test.building.FOLDERS


def loader_for(
    folder: pathlib.Path, files: dict[str, dict[str, object]]
) -> base.lib.datafiles.loader.Loader:
    """A loader reading these files, written into folder."""
    base.test.building.write_files(folder, files)
    return base.lib.datafiles.loader.Loader(folder)


def test_empty_takes_the_folder_away_and_is_fine_when_it_isnt_there(
    tmp_path: pathlib.Path,
) -> None:
    """A second empty finds nothing to take away, and that's no error."""
    (tmp_path / "generated/base").mkdir(parents=True)
    tools.generated.empty(tmp_path)
    assert not (tmp_path / "generated").exists()
    tools.generated.empty(tmp_path)


@pytest.mark.parametrize(
    ("target", "written_at", "expected"),
    [
        ("base/datafiles/mixins/level.json", "base/datafiles/classes/sorcerer.json",
         "../mixins/level.json"),
        ("base/datafiles/mixins/level.json", "base/datafiles/mixins/creature.json", "level.json"),
    ],
)
def test_reference_counts_from_the_schemas_own_folder(
    target: str, written_at: str, expected: str
) -> None:
    """The tool reads a `$ref` from the folder of the schema it's in."""
    assert tools.generated.reference(target, written_at) == expected


def test_with_references_rewrites_each_ref_and_notes_only_schema_files() -> None:
    """A `$ref` to a data file is rewritten but not noted, since its schema is written anyway."""
    found: set[str] = set()
    value: JsonValue = {
        "items": {"$ref": "base/datafiles/schemas/spell.json"},
        "anyOf": [{"$ref": "base/datafiles/mixins/level.json"}],
    }
    result = tools.generated.with_references(
        value, "base/datafiles/schemas/level.json", "base/datafiles/classes/x.json", found
    )
    assert result == {
        "items": {"$ref": "../schemas/spell.json"},
        "anyOf": [{"$ref": "../mixins/level.json"}],
    }
    assert found == {"base/datafiles/schemas/spell.json"}


def test_with_references_keeps_the_part_after_the_hash() -> None:
    """A `$ref` to one field of a schema file notes the file and keeps the field's part."""
    found: set[str] = set()
    value: JsonValue = {"$ref": "base/datafiles/schemas/controller.json#/properties/x"}
    result = tools.generated.with_references(
        value, "base/datafiles/schemas/level.json", "base/datafiles/schemas/level.json", found
    )
    assert result == {"$ref": "controller.json#/properties/x"}
    assert found == {"base/datafiles/schemas/controller.json"}


def test_with_references_points_a_ref_inside_its_schema_at_where_it_came_from() -> None:
    """Copied into a data file's class schema, a `$ref` to its own schema's `$defs` points back
    at that schema file, which is written out too."""
    found: set[str] = set()
    value: JsonValue = {"$ref": "#/$defs/positive"}
    result = tools.generated.with_references(
        value, "base/datafiles/schemas/counted.json", "base/datafiles/classes/x.json", found
    )
    assert result == {"$ref": "../schemas/counted.json#/$defs/positive"}
    assert found == {"base/datafiles/schemas/counted.json"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([{"inherits": ["a.json"]}], True),
        ({"slot": {"inherits": ["a.json"]}}, True),
        ([{"name": "a"}], False),
        (3, False),
    ],
)
def test_holds_inheriting_looks_at_every_depth(value: JsonValue, expected: bool) -> None:
    """An object that inherits, in a list or inside another object, counts."""
    assert tools.generated.holds_inheriting(value) is expected


def test_field_schema_points_at_an_object_with_fields_and_copies_the_rest() -> None:
    """An object with fields of its own is a `$ref` into its schema file, so every class that
    writes it again shares one class for it; a list is copied with its `$ref`s rewritten."""
    found: set[str] = set()
    scores = tools.generated.field_schema(
        "base/datafiles/schemas/creature.json",
        "scores",
        {"type": "object", "properties": {"strength": {"type": "integer"}}},
        "base/datafiles/default_monsters/goblin.json",
        found,
    )
    assert scores == {"$ref": "../schemas/creature.json#/properties/scores"}
    spells = tools.generated.field_schema(
        "base/datafiles/schemas/level.json",
        "spells",
        {"type": "array", "items": {"$ref": "base/datafiles/schemas/spell.json"}},
        "base/datafiles/classes/sorcerer.json",
        found,
    )
    assert spells == {"type": "array", "items": {"$ref": "../schemas/spell.json"}}
    assert found == {"base/datafiles/schemas/creature.json", "base/datafiles/schemas/spell.json"}


def test_class_fields_require_each_field_the_file_gives_or_its_schema_asks_for(
    tmp_path: pathlib.Path,
) -> None:
    """The level mixin gives spells and, through its parent, weapons, and its schema asks for a
    hit die it leaves to its children: all three are fields, and required, but only the two it
    gives have defaults."""
    loader = loader_for(tmp_path, FILES)
    name = "base/datafiles/mixins/level.json"
    properties, required = tools.generated.class_fields(loader, name, loader.load(name), set())
    assert set(required) == {"weapons", "hit_die", "spells"}
    defaults = {
        key
        for key, field in properties.items()
        if "default" in base.lib.datafiles.values.as_object(field, key)
    }
    assert defaults == {"weapons", "spells"}


def test_class_schema_names_the_parents_and_gives_each_field_its_default(
    tmp_path: pathlib.Path,
) -> None:
    """The level mixin's schema has its parent in `allOf`, the fields of the schema file it
    names, and its inherited field written again, each with the file's merged value as its
    default. It gives no hit die, so that field has no default."""
    loader = loader_for(tmp_path, FILES)
    found: set[str] = set()
    schema = tools.generated.class_schema(loader, "base/datafiles/mixins/level.json", found)
    assert schema == {
        "title": "Level",
        "type": "object",
        "allOf": [{"$ref": "proficiencies.json"}],
        "properties": {
            "weapons": {"type": "array", "items": {"type": "string"}, "default": []},
            "hit_die": {"enum": [6, 8]},
            "spells": {"type": "array", "items": {"$ref": "../schemas/spell.json"}, "default": []},
        },
        "required": ["weapons", "hit_die", "spells"],
    }
    assert found == {"base/datafiles/schemas/spell.json"}


def test_class_schema_gives_the_fields_a_file_sets_through_its_parents(
    tmp_path: pathlib.Path,
) -> None:
    """The sorcerer names no schema of its own, so its class writes again only the fields it has
    values for, through its parents, with those values as their defaults."""
    loader = loader_for(tmp_path, FILES)
    schema = tools.generated.class_schema(loader, "base/datafiles/classes/sorcerer.json", set())
    assert schema["allOf"] == [
        {"$ref": "../mixins/level.json"},
        {"$ref": "../mixins/simple_weapons.json"},
    ]
    fields = base.lib.datafiles.values.as_object(schema["properties"], "properties")
    defaults = {
        key: base.lib.datafiles.values.as_object(field, key)["default"]
        for key, field in fields.items()
    }
    assert defaults == {"weapons": ["club"], "hit_die": 6, "spells": []}


def test_class_schema_gives_a_stack_no_default(tmp_path: pathlib.Path) -> None:
    """A field holding objects that inherit gets no default, so it's given when the object is
    made, by base/lib/datafiles/objects.py."""
    loader = loader_for(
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
    schema = tools.generated.class_schema(loader, "iver.json", set())
    assert schema["properties"] == {"levels": {"type": "array"}}
    assert schema["required"] == ["levels"]


def test_write_json_makes_its_folders(tmp_path: pathlib.Path) -> None:
    """The folders the path needs are made first."""
    tools.generated.write_json(tmp_path / "a/b/c.json", {"x": [1]})
    assert json.loads((tmp_path / "a/b/c.json").read_text(encoding="utf-8")) == {"x": [1]}


def test_write_schemas_writes_each_class_schema_and_marks_the_abstract_ones(
    tmp_path: pathlib.Path,
) -> None:
    """Each data file's class schema goes in at its own path, with the schema files its fields
    name, and the abstract files are marked by their schema's path."""
    base.test.building.write_files(tmp_path, FILES)
    into = tmp_path / "schemas_out"
    abstract = tools.generated.write_schemas(tmp_path, FOLDERS, into)
    assert abstract == {
        "base/datafiles/mixins/level.json#": {"abstract": True},
        "base/datafiles/mixins/proficiencies.json#": {"abstract": True},
        "base/datafiles/mixins/simple_weapons.json#": {"abstract": True},
    }
    assert (into / "base/datafiles/classes/sorcerer.json").exists()
    assert (into / "base/datafiles/schemas/spell.json").exists()


def test_folder_packages_bring_in_only_each_folders_own_classes() -> None:
    """A folder's package names its own files' classes, and not those of the folders inside it."""
    packages = tools.generated.folder_packages(
        [
            "base/datafiles/mixins/full_caster.json",
            "base/datafiles/mixins/level.json",
            "base/datafiles/mixins/sizes/medium.json",
        ]
    )
    assert packages == {
        "base/datafiles/mixins": (
            '"""The classes of the data files in this folder."""\n'
            "\n"
            "from .full_caster import FullCaster\n"
            "from .level import Level\n"
            "\n"
            "__all__ = [\n"
            '    "FullCaster",\n'
            '    "Level",\n'
            "]\n"
        ),
        "base/datafiles/mixins/sizes": (
            '"""The classes of the data files in this folder."""\n'
            "\n"
            "from .medium import Medium\n"
            "\n"
            "__all__ = [\n"
            '    "Medium",\n'
            "]\n"
        ),
    }


def test_build_makes_each_files_class_with_its_parents_as_bases(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sorcerer's class has Level and SimpleWeapons as bases, and an object of it made with
    nothing passed in has the file's merged values. Level, an abstract file's class, can't be
    made at all."""
    base.test.building.write_files(tmp_path, FILES)
    tools.test.building.use_classes_built_in(tmp_path, monkeypatch)
    sorcerer_class = base.lib.datafiles.objects.class_of("base/datafiles/classes/sorcerer.json")
    level_class = base.lib.datafiles.objects.class_of("base/datafiles/mixins/level.json")
    weapons_class = base.lib.datafiles.objects.class_of(
        "base/datafiles/mixins/simple_weapons.json"
    )
    assert sorcerer_class.__bases__ == (level_class, weapons_class)
    sorcerer = sorcerer_class()
    assert (sorcerer.weapons, sorcerer.hit_die, sorcerer.spells) == (("club",), 6, ())
    assert inspect.isabstract(level_class)
    with pytest.raises(TypeError, match="Can't instantiate abstract class"):
        level_class(weapons=(), hit_die=6, spells=())


def test_build_takes_away_classes_from_files_that_are_gone(tmp_path: pathlib.Path) -> None:
    """A module left from an old data file doesn't survive the next build."""
    base.test.building.write_files(tmp_path, FILES)
    (tmp_path / "generated/base").mkdir(parents=True)
    (tmp_path / "generated/base/old_file.py").write_text("", encoding="utf-8")
    tools.test.building.build_in(tmp_path)
    assert not (tmp_path / "generated/base/old_file.py").exists()


def test_build_leaves_the_classes_current(tmp_path: pathlib.Path) -> None:
    """What the build writes down passes the program's start-up check."""
    base.test.building.write_files(tmp_path, FILES)
    tools.test.building.build_in(tmp_path)
    assert base.lib.generated.is_current(tmp_path, FOLDERS)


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
    base.test.building.write_files(tmp_path, FILES)
    tools.test.building.build_in(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert tools.generated.main(arguments) == status
    assert (tmp_path / "generated/__init__.py").exists() is left
