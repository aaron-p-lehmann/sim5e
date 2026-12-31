"""Tests of base/lib/datafiles.py: merging what a file inherits, taking away what it removes,
merging the objects inside a file that inherit, checking a merged file against the schemas its
ancestors name, and making an object from it. Each test reads small files it writes itself, and
the object tests use small dataclasses of their own in place of generated ones."""

import collections.abc
import dataclasses
import json
import pathlib

import pytest

import base.lib.datafiles

type JsonValue = base.lib.datafiles.JsonValue
type JsonObject = base.lib.datafiles.JsonObject

pytestmark = [pytest.mark.datafiles]


def write_files(folder: pathlib.Path, files: dict[str, object]) -> base.lib.datafiles.Loader:
    """Write each file, by its path, into folder, and return a loader that reads from it."""
    for name, values in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values), encoding="utf-8")
    return base.lib.datafiles.Loader(folder)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("base/datafiles/schemas/creature.json", True),
        ("base/datafiles/mixins/creature.json", False),
    ],
)
def test_is_schema_file_goes_by_the_schemas_folder(name: str, expected: bool) -> None:
    """A file in a schemas folder is plain JSON Schema; any other is a data file."""
    assert base.lib.datafiles.is_schema_file(name) is expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("base/datafiles/mixins/full_caster.json", "FullCaster"),
        ("base/datafiles/classes/sorcerer.json", "Sorcerer"),
    ],
)
def test_class_name_capitalizes_each_word_of_the_file_name(name: str, expected: str) -> None:
    """The class is named for the file, its words joined and capitalized."""
    assert base.lib.datafiles.class_name(name) == expected


@pytest.mark.parametrize(
    ("earlier", "later", "merged"),
    [
        (1, 2, 2),
        ("goblin", "undead", "undead"),
        ([1, 2], [3], [1, 2, 3]),
        ({"a_key": 1, "b_key": 2}, {"b_key": 3, "c_key": 4}, {"a_key": 1, "b_key": 3, "c_key": 4}),
        ({"outer": {"inner": [1], "kept": 1}}, {"outer": {"inner": [2]}},
         {"outer": {"inner": [1, 2], "kept": 1}}),
    ],
)
def test_merge_follows_the_rule_for_each_kind_of_value(
    earlier: JsonValue, later: JsonValue, merged: JsonValue
) -> None:
    """A plain value: the later wins. Lists join in order. Objects merge key by key, with the same
    rules inside."""
    assert base.lib.datafiles.merge(earlier, later, "file.json") == merged


@pytest.mark.parametrize(("earlier", "later"), [({"rules": []}, {"rules": {}}), ([1], 2)])
def test_merge_refuses_values_of_different_kinds(earlier: JsonValue, later: JsonValue) -> None:
    """No rule merges an object with a list, or either with a plain value, so the message names
    where they met."""
    with pytest.raises(base.lib.datafiles.DataFileError, match="file.json"):
        base.lib.datafiles.merge(earlier, later, "file.json")


@pytest.mark.parametrize(
    ("remove", "message"),
    [
        ({"rules": ["Pack Tactics"]}, r"rules: removed, but no ancestor gave \['Pack Tactics'\]"),
        ({"senses": ["darkvision"]}, "senses: removed, but no ancestor gave it"),
        ({"rules": {"name": "Nimble Escape"}}, "rules: remove a list's items by name"),
        ({"speeds": {"flying": ["fast"]}}, "speeds/flying: removed, but no ancestor gave it"),
    ],
)
def test_check_given_refuses_what_no_ancestor_gave(remove: JsonObject, message: str) -> None:
    """A removal that matches nothing is most likely a misspelling, so it's an error naming the
    field; so is one in the wrong shape."""
    given: JsonObject = {"rules": [{"name": "Nimble Escape"}], "speeds": {"walking": 30}}
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        base.lib.datafiles.check_given(given, remove, "file.json")


def test_take_away_removes_items_by_name_and_inside_objects() -> None:
    """remove names a list's items by their name, or as plain words, and reaches into objects."""
    values: JsonObject = {
        "rules": [{"name": "Nimble Escape"}, {"name": "Darkvision"}],
        "senses": {"kinds": ["darkvision", "smell"]},
    }
    remove: JsonObject = {"rules": ["Darkvision"], "senses": {"kinds": ["darkvision"]}}
    assert base.lib.datafiles.take_away(values, remove, values) == {
        "rules": [{"name": "Nimble Escape"}],
        "senses": {"kinds": ["smell"]},
    }


def test_take_away_leaves_a_copy_a_sibling_parent_gave() -> None:
    """Only as many copies go as the file's own ancestors gave, from the end, so another
    parent's Common stays."""
    merged: JsonObject = {"languages": ["common", "goblin", "common"]}
    given: JsonObject = {"languages": ["common"]}
    assert base.lib.datafiles.take_away(merged, {"languages": ["common"]}, given) == {
        "languages": ["common", "goblin"]
    }


@pytest.mark.parametrize(
    ("items", "count", "expected"),
    [
        (["a", "b", "a"], 1, ["a", "b"]),
        (["a", "b", "a"], 2, ["b"]),
        (["a", {"name": "a"}], 1, ["a"]),
        (["b"], 1, ["b"]),
    ],
)
def test_without_last_drops_the_last_matching_items(
    items: list[JsonValue], count: int, expected: list[JsonValue]
) -> None:
    """Items match by being the name or by having it as their `name`; with none left to match,
    the rest stay."""
    assert base.lib.datafiles.without_last(items, "a", count) == expected


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"inherits": "base/datafiles/mixins/level.json"}, "f.json/inherits: give a list of paths"),
        ({"inherits": [3]}, "f.json/inherits: give a list of paths"),
        ({"remove": ["languages"]}, "f.json/remove: give an object"),
    ],
)
def test_inherits_and_remove_must_have_their_shapes(
    tmp_path: pathlib.Path, values: dict[str, object], message: str
) -> None:
    """A string in place of a list would otherwise be read a letter at a time."""
    loader = write_files(tmp_path, {"f.json": values})
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        loader.load("f.json")


def test_parents_merge_in_their_order_and_the_file_over_them(tmp_path: pathlib.Path) -> None:
    """The second parent's plain values win over the first's, lists join in the parents' order,
    and the file's own values win over both."""
    loader = write_files(
        tmp_path,
        {
            "goblin.json": {"type": "humanoid", "speed": 30, "rules": ["Nimble Escape"]},
            "undead.json": {"type": "undead", "speed": 20, "rules": ["Undead Fortitude"]},
            "zombie_goblin.json": {"inherits": ["goblin.json", "undead.json"], "speed": 25},
        },
    )
    assert loader.load("zombie_goblin.json") == {
        "type": "undead",
        "speed": 25,
        "rules": ["Nimble Escape", "Undead Fortitude"],
    }


def test_a_file_two_parents_share_is_merged_once(tmp_path: pathlib.Path) -> None:
    """Both parents start from the creature file, so its list would come twice if each parent
    brought its own copy."""
    loader = write_files(
        tmp_path,
        {
            "creature.json": {"rules": ["Opportunity Attack"]},
            "goblin.json": {"inherits": ["creature.json"], "rules": ["Nimble Escape"]},
            "undead.json": {"inherits": ["creature.json"], "rules": ["Undead Fortitude"]},
            "zombie_goblin.json": {"inherits": ["goblin.json", "undead.json"]},
        },
    )
    assert loader.ancestors(["goblin.json", "undead.json"], ()) == [
        "creature.json",
        "goblin.json",
        "undead.json",
    ]
    assert loader.load("zombie_goblin.json")["rules"] == [
        "Opportunity Attack",
        "Nimble Escape",
        "Undead Fortitude",
    ]


def test_a_file_removes_what_its_own_ancestors_gave(tmp_path: pathlib.Path) -> None:
    """The goblin zombie takes Nimble Escape out by name; it came from goblin, its parent."""
    loader = write_files(
        tmp_path,
        {
            "goblin.json": {"rules": ["Nimble Escape", "Darkvision"]},
            "undead.json": {"rules": ["Undead Fortitude"]},
            "zombie_goblin.json": {
                "inherits": ["goblin.json", "undead.json"],
                "remove": {"rules": ["Nimble Escape"]},
            },
        },
    )
    assert loader.load("zombie_goblin.json")["rules"] == ["Darkvision", "Undead Fortitude"]


def test_a_file_cant_remove_what_a_sibling_parent_gave(tmp_path: pathlib.Path) -> None:
    """undead comes after goblin on the zombie's line, but goblin isn't undead's ancestor, so
    undead's removal of Nimble Escape is an error."""
    loader = write_files(
        tmp_path,
        {
            "goblin.json": {"rules": ["Nimble Escape"]},
            "undead.json": {"rules": ["Undead Fortitude"], "remove": {"rules": ["Nimble Escape"]}},
            "zombie_goblin.json": {"inherits": ["goblin.json", "undead.json"]},
        },
    )
    with pytest.raises(base.lib.datafiles.DataFileError, match="undead.json/rules: removed"):
        loader.load("zombie_goblin.json")


def test_abstract_and_the_files_own_keys_are_not_inherited(tmp_path: pathlib.Path) -> None:
    """A child of an abstract file isn't abstract, and the merged values hold neither file's
    `abstract`, `inherits` or `remove`, while `schema` lists join."""
    loader = write_files(
        tmp_path,
        {
            "level.json": {"abstract": True, "schema": ["level_schema.json"], "hit_die": 8},
            "sorcerer.json": {"inherits": ["level.json"], "hit_die": 6},
        },
    )
    assert loader.is_abstract("level.json")
    assert not loader.is_abstract("sorcerer.json")
    assert loader.load("sorcerer.json") == {"schema": ["level_schema.json"], "hit_die": 6}


def test_an_object_inside_a_file_inherits_and_keeps_its_parents(tmp_path: pathlib.Path) -> None:
    """Each of a character's levels inherits the sorcerer's file and adds its choices; the merged
    object keeps its `inherits`, which says what class it's an object of."""
    loader = write_files(
        tmp_path,
        {
            "sorcerer.json": {"hit_die": 6, "spells": ["Fire Bolt"]},
            "character.json": {
                "levels": [{"inherits": ["sorcerer.json"], "spells": ["Shield"]}],
            },
        },
    )
    assert loader.load("character.json") == {
        "levels": [{"inherits": ["sorcerer.json"], "hit_die": 6, "spells": ["Fire Bolt", "Shield"]}]
    }


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"loop.json": {"inherits": ["loop.json"]}}, "loop.json: inherits from itself"),
        ({"loop.json": {"inherits": ["missing.json"]}}, "missing.json: .*No such file"),
        ({"loop.json": ["not", "an", "object"]}, "loop.json: a data file holds one object"),
    ],
)
def test_a_file_that_cant_be_merged_is_named(
    tmp_path: pathlib.Path, files: dict[str, object], message: str
) -> None:
    """A file that inherits from itself, a parent that isn't there, and a file that isn't one
    object each raise an error naming the file."""
    loader = write_files(tmp_path, files)
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        loader.load("loop.json")


SCHEMA_FILES = {
    "base/datafiles/schemas/level.json": {
        "type": "object",
        "required": ["hit_die", "spells"],
        "properties": {
            "hit_die": {"enum": [6, 8, 10, 12]},
            "spells": {"type": "array", "items": {"$ref": "base/datafiles/schemas/spell.json"}},
        },
    },
    "base/datafiles/schemas/spell.json": {"type": "string", "minLength": 1},
    "base/datafiles/schemas/character.json": {
        "type": "object",
        "required": ["levels"],
        "properties": {
            "levels": {"type": "array", "items": {"$ref": "base/datafiles/mixins/level.json"}}
        },
    },
    "base/datafiles/mixins/level.json": {
        "abstract": True,
        "schema": ["base/datafiles/schemas/level.json"],
        "spells": [],
    },
    "base/datafiles/mixins/character.json": {
        "abstract": True,
        "schema": ["base/datafiles/schemas/character.json"],
        "levels": [],
    },
}


@pytest.mark.parametrize(
    ("name", "values", "message"),
    [
        ("sorcerer.json", {"inherits": ["base/datafiles/mixins/level.json"]},
         "sorcerer.json/: 'hit_die' is a required property"),
        ("sorcerer.json", {"inherits": ["base/datafiles/mixins/level.json"], "hit_die": 7},
         "sorcerer.json/hit_die: 7 is not one of"),
        ("sorcerer.json",
         {"inherits": ["base/datafiles/mixins/level.json"], "hit_die": 6, "spells": [""]},
         "sorcerer.json/spells/0: '' should be non-empty"),
        ("sorcerer.json",
         {"inherits": ["base/datafiles/mixins/level.json"], "hit_die": 6, "spels": []},
         "sorcerer.json/spels: no schema it names lists this field"),
        ("iver.json",
         {"inherits": ["base/datafiles/mixins/character.json"], "levels": [{"hit_die": 6}]},
         "iver.json/levels/0: 'spells' is a required property"),
    ],
)
def test_check_names_the_file_and_field_that_fail(
    tmp_path: pathlib.Path, name: str, values: dict[str, object], message: str
) -> None:
    """A file is checked against the schemas its ancestors name, following `$ref`s to schema
    files and to data files' schemas, both written as paths from the top folder, and a field none
    of those schemas lists is an error."""
    loader = write_files(tmp_path, {**SCHEMA_FILES, name: values})
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        base.lib.datafiles.Checker(loader).check(name)


def test_check_reports_every_problem_with_inner_objects_checked_too(
    tmp_path: pathlib.Path,
) -> None:
    """A level inside a character is checked against its own ancestors' schemas as well as the
    character's, and every problem is listed once, not just the first."""
    loader = write_files(
        tmp_path,
        {
            **SCHEMA_FILES,
            "sorcerer.json": {"inherits": ["base/datafiles/mixins/level.json"], "hit_die": 6},
            "iver.json": {
                "inherits": ["base/datafiles/mixins/character.json"],
                "levels": [{"inherits": ["sorcerer.json"], "hit_die": 5, "spells": [""]}],
            },
        },
    )
    with pytest.raises(base.lib.datafiles.DataFileError) as raised:
        base.lib.datafiles.Checker(loader).check("iver.json")
    assert str(raised.value).splitlines() == [
        "iver.json/levels/0/hit_die: 5 is not one of [6, 8, 10, 12]",
        "iver.json/levels/0/spells/0: '' should be non-empty",
    ]


def test_check_passes_an_abstract_file_without_its_childrens_fields(
    tmp_path: pathlib.Path,
) -> None:
    """The level mixin gives no hit die, which the files that inherit it give, so it passes."""
    loader = write_files(tmp_path, SCHEMA_FILES)
    checker = base.lib.datafiles.Checker(loader)
    assert checker.check("base/datafiles/mixins/level.json") == {
        "schema": ["base/datafiles/schemas/level.json"],
        "spells": [],
    }


@dataclasses.dataclass(frozen=True, kw_only=True)
class AbstractLevel:
    """Stands in for a generated mixin's class, which a stack's field asks for."""

    hit_die: int
    spells: collections.abc.Sequence[str]


@dataclasses.dataclass(frozen=True, kw_only=True)
class SorcererLevel(AbstractLevel):
    """Stands in for the generated class of a file that inherits the level mixin."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class CharacterWithStack:
    """Stands in for a generated class with a stack, a map and a field that can be empty."""

    levels: collections.abc.Sequence[AbstractLevel]
    speeds: collections.abc.Mapping[str, int]
    title: str | None


def stand_in_classes(name: str) -> type:
    """class_of for the stand-ins, so no generated class is needed."""
    return {
        "sorcerer.json": SorcererLevel,
        "fighter.json": CharacterWithStack,
        "iver.json": CharacterWithStack,
    }[name]


def test_make_builds_stacks_as_their_parents_class_and_freezes_lists_and_maps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A level that inherits the sorcerer's file becomes a SorcererLevel where an AbstractLevel is
    asked for, a list becomes a tuple and an object a frozendict."""
    monkeypatch.setattr(base.lib.datafiles, "class_of", stand_in_classes)
    values: JsonObject = {
        "schema": ["character.json"],
        "levels": [{"inherits": ["sorcerer.json"], "hit_die": 6, "spells": ["Shield"]}],
        "speeds": {"walking": 30},
        "title": None,
    }
    made = base.lib.datafiles.make(CharacterWithStack, values, "iver.json")
    assert made == CharacterWithStack(
        levels=(SorcererLevel(hit_die=6, spells=("Shield",)),),
        speeds=frozendict({"walking": 30}),
        title=None,
    )


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"levels": [], "speeds": {}, "title": None, "colour": "red"},
         r"iver.json: CharacterWithStack has no field \['colour'\]"),
        ({"levels": [], "speeds": {}}, "iver.json: .*missing 1 required keyword-only argument"),
        ({"levels": [{"inherits": ["fighter.json"]}], "speeds": {}, "title": None},
         "iver.json/levels/0: CharacterWithStack isn't a"),
        ({"levels": [{"inherits": ["sorcerer.json", "fighter.json"]}], "speeds": {}, "title": None},
         "iver.json/levels/0: an object inheriting several files"),
    ],
)
def test_make_names_the_field_it_cant_fill(
    monkeypatch: pytest.MonkeyPatch, values: JsonObject, message: str
) -> None:
    """A field the class doesn't have, one it needs but isn't given, a level of the wrong class
    and an object with several parents each fail with the file and the field named."""
    monkeypatch.setattr(base.lib.datafiles, "class_of", stand_in_classes)
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        base.lib.datafiles.make(CharacterWithStack, values, "iver.json")


def test_build_makes_a_checked_file_into_an_object_of_its_class(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file is loaded, checked and made into an object of the class built for it."""
    monkeypatch.setattr(base.lib.datafiles, "class_of", stand_in_classes)
    level_schema = "base/datafiles/schemas/level.json"
    character_schema = "base/datafiles/schemas/character.json"
    loader = write_files(
        tmp_path,
        {
            level_schema: {"properties": {"hit_die": {}, "spells": {}}},
            character_schema: {"properties": {"levels": {}, "speeds": {}, "title": {}}},
            "sorcerer.json": {"schema": [level_schema], "hit_die": 6, "spells": []},
            "iver.json": {
                "schema": [character_schema],
                "levels": [{"inherits": ["sorcerer.json"]}],
                "speeds": {},
                "title": "Sir",
            },
        },
    )
    made = base.lib.datafiles.build(base.lib.datafiles.Checker(loader), "iver.json")
    assert made == CharacterWithStack(
        levels=(SorcererLevel(hit_die=6, spells=()),), speeds=frozendict(), title="Sir"
    )


def test_class_of_names_a_file_with_no_class_built() -> None:
    """A file whose class wasn't generated, such as one written after the last build, says so."""
    with pytest.raises(base.lib.datafiles.DataFileError, match="no class built for it"):
        base.lib.datafiles.class_of("nowhere/no_such_file.json")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([1, [2, 3]], (1, (2, 3))),
        ({"a": [1], "b": {"c": 2}}, frozendict({"a": (1,), "b": frozendict({"c": 2})})),
        ("text", "text"),
    ],
)
def test_frozen_makes_every_list_a_tuple_and_every_dict_a_frozendict(
    value: object, expected: object
) -> None:
    """At every depth, and anything else is left as it is."""
    assert base.lib.datafiles.frozen(value) == expected


@dataclasses.dataclass(frozen=True, kw_only=True)
class FreezesItsDefaults:
    """Stands in for a generated class, which freezes its fields after __init__."""

    spells: collections.abc.Sequence[str] = dataclasses.field(default_factory=lambda: ["bless"])

    def __post_init__(self) -> None:
        """Freeze the lists the defaults give, as a generated class does."""
        base.lib.datafiles.freeze_fields(self)


def test_freeze_fields_freezes_what_the_defaults_give() -> None:
    """An object made with its class's list default holds a tuple, so it can't be changed."""
    assert FreezesItsDefaults().spells == ("bless",)


def test_convert_refuses_a_union_of_two_kinds_it_would_build_differently() -> None:
    """With a list on one side, it can't tell which to make, so it says so rather than guess."""
    with pytest.raises(base.lib.datafiles.DataFileError, match="f.json/x: can't tell which"):
        base.lib.datafiles.convert(collections.abc.Sequence[int] | str, [1], "f.json/x")


def test_convert_passes_a_union_of_plain_values_through() -> None:
    """An ability score's name or "spellcasting" is a string either way, so nothing is guessed."""
    assert base.lib.datafiles.convert(int | str, "spellcasting", "f.json/x") == "spellcasting"


def test_unknown_fields_follows_all_of_into_other_schema_files(tmp_path: pathlib.Path) -> None:
    """A field that a schema takes in with `allOf`, inline or by `$ref`, is allowed; anything
    else is named."""
    loader = write_files(
        tmp_path,
        {
            "base/datafiles/schemas/part.json": {"properties": {"hp": {}}},
            "base/datafiles/schemas/whole.json": {
                "properties": {"name": {}},
                "allOf": [
                    {"$ref": "base/datafiles/schemas/part.json"},
                    {"properties": {"speed": {}}},
                ],
            },
        },
    )
    values: JsonObject = {
        "schema": ["base/datafiles/schemas/whole.json"],
        "name": "Grik",
        "hp": 7,
        "speed": 30,
        "colour": "green",
    }
    assert base.lib.datafiles.Checker(loader).unknown_fields(values, "w.json") == [
        "w.json/colour: no schema it names lists this field"
    ]


def test_read_reads_each_file_once_and_hands_out_copies(tmp_path: pathlib.Path) -> None:
    """A later change on disk isn't seen by the same Loader, and changing what read returned
    doesn't change the next read."""
    loader = write_files(tmp_path, {"f.json": {"spells": ["bless"]}})
    first = loader.read("f.json")
    first["spells"] = []
    (tmp_path / "f.json").write_text('{"spells": ["shield"]}', encoding="utf-8")
    assert loader.read("f.json") == {"spells": ["bless"]}
