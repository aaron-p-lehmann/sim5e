"""Tests of base/lib/datafiles/objects.py: turning merged values into objects of the generated
classes, with every list a tuple and every object a frozendict. The tests use small dataclasses
of their own in place of generated ones, so no build is needed."""

import abc
import collections.abc
import dataclasses
import pathlib
import sys
import types

import pytest

import base.lib.datafiles.checker
import base.lib.datafiles.loader
import base.lib.datafiles.objects
import base.lib.datafiles.values
import base.test.building

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject

pytestmark = [pytest.mark.datafiles]

type Distance = int
type Preferences = collections.abc.Sequence[str]
type PreferencesAgain = Preferences


@dataclasses.dataclass(frozen=True, kw_only=True)
class StandsInForLevel:
    """Stands in for a generated mixin's class, which a stack's field asks for."""

    hit_die: int
    spells: collections.abc.Sequence[str]


@dataclasses.dataclass(frozen=True, kw_only=True)
class StandsInForSorcerer(StandsInForLevel):
    """Stands in for the class of a file that inherits the level mixin."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class StandsInForCharacter:
    """Stands in for a generated class with a stack, a map and a field that can be empty."""

    levels: collections.abc.Sequence[StandsInForLevel]
    speeds: collections.abc.Mapping[str, int]
    title: str | None


@dataclasses.dataclass(frozen=True, init=False)
class StandsInForAbstractCreature(abc.ABC):
    """Stands in for an abstract file's class, made as the generated ones are."""

    @abc.abstractmethod
    def __init__(self) -> None:
        """Only its children can be made."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class FreezesItsDefaults:
    """Stands in for a generated class, which freezes its fields after __init__."""

    spells: collections.abc.Sequence[str] = dataclasses.field(default_factory=lambda: ["Bless"])

    def __post_init__(self) -> None:
        """Freeze the list the default gives, as a generated class does."""
        base.lib.datafiles.objects.freeze_fields(self)


def stand_in_class_of(name: str) -> type:
    """class_of for the stand-ins, so no generated class is needed."""
    return {
        "sorcerer.json": StandsInForSorcerer,
        "fighter.json": StandsInForCharacter,
        "iver.json": StandsInForCharacter,
        "creature.json": StandsInForAbstractCreature,
    }[name]


@pytest.fixture(name="stand_ins")
def fixture_stand_ins(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have class_of find the stand-ins for the rest of the test."""
    monkeypatch.setattr(base.lib.datafiles.objects, "class_of", stand_in_class_of)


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
    """At every depth; anything else is left as it is."""
    assert base.lib.datafiles.objects.frozen(value) == expected


def test_freeze_fields_freezes_what_the_defaults_give() -> None:
    """An object made with its class's list default holds a tuple, so it can't be changed."""
    assert FreezesItsDefaults().spells == ("Bless",)


def test_class_of_finds_the_class_in_the_folders_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The package's path follows the file's folder, under the generated package, and the class is
    named for the file."""
    module_name = "generated.base.datafiles.classes"
    module = types.ModuleType(module_name)
    setattr(module, "WildSorcerer", StandsInForSorcerer)
    monkeypatch.setitem(sys.modules, module_name, module)
    found = base.lib.datafiles.objects.class_of("base/datafiles/classes/wild_sorcerer.json")
    assert found is StandsInForSorcerer


@pytest.mark.parametrize(
    "name", ["nowhere/no_such_file.json", "base/datafiles/classes/no_such_file.json"]
)
def test_class_of_names_a_file_with_no_class_built(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """A file whose class wasn't built, such as one written after the last build, says so, whether
    its folder has no package or the package has no class for it."""
    module_name = "generated.base.datafiles.classes"
    monkeypatch.setitem(sys.modules, module_name, types.ModuleType(module_name))
    with pytest.raises(base.lib.datafiles.values.DataFileError, match="no class built for it"):
        base.lib.datafiles.objects.class_of(name)


@pytest.mark.parametrize(
    ("hint", "expected"),
    [(Distance, int), (PreferencesAgain, collections.abc.Sequence[str]), (str, str)],
)
def test_unaliased_looks_through_type_aliases(hint: object, expected: object) -> None:
    """An alias of an alias is looked through too; a plain type stays as it is."""
    assert base.lib.datafiles.objects.unaliased(hint) == expected


@pytest.mark.parametrize(
    ("hint", "expected"),
    [
        (StandsInForLevel, True),
        (Preferences, True),
        (collections.abc.Sequence[str], True),
        (collections.abc.Mapping[str, int], True),
        (str, False),
        (int | None, False),
    ],
)
def test_is_built_is_true_for_classes_lists_and_maps(hint: object, expected: bool) -> None:
    """convert builds generated classes, tuples and frozendicts; a plain value passes as it is."""
    assert base.lib.datafiles.objects.is_built(hint) is expected


@pytest.mark.parametrize(
    ("hint", "value", "expected"),
    [
        (collections.abc.Sequence[int], [1, 2], (1, 2)),
        (collections.abc.Mapping[str, int], {"a": 1}, frozendict({"a": 1})),
        (collections.abc.Sequence[str] | None, ["a"], ("a",)),
        (int | None, None, None),
        (int | str, "a", "a"),
        (Preferences | None, ["a"], ("a",)),
        (int, 3, 3),
    ],
)
def test_convert_makes_lists_tuples_and_objects_frozendicts(
    hint: object, value: JsonValue, expected: object
) -> None:
    """None stays None where the field allows it, a union of plain values passes through, and a
    plain value stays as it is."""
    assert base.lib.datafiles.objects.convert(hint, value, "f.json") == expected


def test_convert_makes_an_object_of_a_generated_class() -> None:
    """An object whose field asks for a class, and that inherits nothing, is made of that class."""
    made = base.lib.datafiles.objects.convert(
        StandsInForLevel, {"hit_die": 6, "spells": []}, "f.json"
    )
    assert made == StandsInForLevel(hit_die=6, spells=())


def test_convert_refuses_a_union_of_two_kinds_it_would_build_differently() -> None:
    """It can't tell which class the data file means."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match="can't tell which"):
        base.lib.datafiles.objects.convert(StandsInForLevel | str, {}, "f.json")


@pytest.mark.usefixtures("stand_ins")
def test_make_builds_a_stack_as_its_parents_class() -> None:
    """A level that inherits the sorcerer's file is made a sorcerer where a level is asked for;
    a list becomes a tuple, an object a frozendict, and the loader's keys aren't fields."""
    values: JsonObject = {
        "schema": ["character.json"],
        "levels": [{"inherits": ["sorcerer.json"], "hit_die": 6, "spells": ["Shield"]}],
        "speeds": {"walking": 30},
        "title": None,
    }
    made = base.lib.datafiles.objects.make(StandsInForCharacter, values, "iver.json")
    assert made == StandsInForCharacter(
        levels=(StandsInForSorcerer(hit_die=6, spells=("Shield",)),),
        speeds=frozendict({"walking": 30}),
        title=None,
    )


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"levels": [], "speeds": {}, "title": None, "colour": "red"},
         r"iver.json: StandsInForCharacter has no field \['colour'\]"),
        ({"levels": [], "speeds": {}}, "iver.json: .*missing 1 required keyword-only argument"),
    ],
)
def test_make_names_the_field_it_cant_fill(values: JsonObject, message: str) -> None:
    """A field the class doesn't have and one it needs but isn't given each name the file."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        base.lib.datafiles.objects.make(StandsInForCharacter, values, "iver.json")


@pytest.mark.usefixtures("stand_ins")
def test_make_inheriting_makes_an_object_of_its_parents_class() -> None:
    """The sorcerer's class is a level's subclass, so it fits."""
    value: JsonObject = {"inherits": ["sorcerer.json"], "hit_die": 6, "spells": []}
    made = base.lib.datafiles.objects.make_inheriting(StandsInForLevel, value, "f.json/levels/0")
    assert made == StandsInForSorcerer(hit_die=6, spells=())


@pytest.mark.usefixtures("stand_ins")
@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({"inherits": ["fighter.json"]}, "f.json: StandsInForCharacter isn't a"),
        ({"inherits": ["sorcerer.json", "fighter.json"]}, "f.json: an object inheriting several"),
        ({"inherits": ["creature.json"]}, "f.json: creature.json is abstract, so nothing"),
    ],
)
def test_make_inheriting_names_what_cant_be_made(value: JsonObject, message: str) -> None:
    """An object of the wrong class, one with several parents and one of an abstract file's
    class each fail, naming the field."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        base.lib.datafiles.objects.make_inheriting(StandsInForLevel, value, "f.json")


@pytest.mark.usefixtures("stand_ins")
def test_build_makes_a_checked_file_into_an_object_of_its_class(tmp_path: pathlib.Path) -> None:
    """A file is loaded, checked and made into an object of the class built for it."""
    level_schema = "base/datafiles/schemas/level.json"
    character_schema = "base/datafiles/schemas/character.json"
    base.test.building.write_files(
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
    checker = base.lib.datafiles.checker.Checker(base.lib.datafiles.loader.Loader(tmp_path))
    made = base.lib.datafiles.objects.build(checker, "iver.json")
    assert made == StandsInForCharacter(
        levels=(StandsInForSorcerer(hit_die=6, spells=()),), speeds=frozendict(), title="Sir"
    )
