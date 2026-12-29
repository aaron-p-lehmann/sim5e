"""Tests of base/lib/datafiles.py: merging what a file inherits, taking away what it removes,
and checking a merged file against its merged schema. The merging tests read small files they
write themselves; the schema tests use base's own schemas."""

import json
import pathlib

import pytest

import base.lib.datafiles
import generated.base.attack_rules
import generated.base.unit

pytestmark = [pytest.mark.datafiles]

ROOT = pathlib.Path(__file__).parent.parent.parent
SCHEMAS = "base/datafiles/schemas"


def write_files(folder: pathlib.Path, files: dict[str, object]) -> base.lib.datafiles.Loader:
    """Write each file, by its name, into folder, and return a loader that reads from it."""
    for name, values in files.items():
        (folder / name).write_text(json.dumps(values), encoding="utf-8")
    return base.lib.datafiles.Loader(folder)


def base_data_files() -> base.lib.datafiles.DataFiles:
    """The repo's data files, checked against base's merged schemas."""
    loader = base.lib.datafiles.Loader(ROOT)
    return base.lib.datafiles.DataFiles(loader, base.lib.datafiles.merged_schemas(loader, SCHEMAS))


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
    earlier: object, later: object, merged: object
) -> None:
    """A plain value: the later wins. Lists join in order. Objects merge key by key, with the same
    rules inside."""
    assert base.lib.datafiles.merge(earlier, later, "file.json") == merged


def test_merge_refuses_an_object_over_a_list() -> None:
    """No rule merges an object with a list, so the message names where they met."""
    with pytest.raises(base.lib.datafiles.DataFileError, match="file.json/rules"):
        base.lib.datafiles.merge({"rules": []}, {"rules": {}}, "file.json")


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
    """Both parents start from the unit file, so its list would come twice if each parent brought
    its own copy."""
    loader = write_files(
        tmp_path,
        {
            "unit.json": {"rules": ["Opportunity Attack"]},
            "goblin.json": {"inherits": ["unit.json"], "rules": ["Nimble Escape"]},
            "undead.json": {"inherits": ["unit.json"], "rules": ["Undead Fortitude"]},
            "zombie_goblin.json": {"inherits": ["goblin.json", "undead.json"]},
        },
    )
    assert loader.load("zombie_goblin.json")["rules"] == [
        "Opportunity Attack",
        "Nimble Escape",
        "Undead Fortitude",
    ]


def test_remove_takes_away_items_by_name_inside_objects_too(tmp_path: pathlib.Path) -> None:
    """remove names a list's items by their name, or as plain words, and reaches into objects."""
    loader = write_files(
        tmp_path,
        {
            "goblin.json": {
                "rules": [{"name": "Nimble Escape"}, {"name": "Darkvision"}],
                "senses": {"kinds": ["darkvision", "smell"]},
            },
            "blind_goblin.json": {
                "inherits": ["goblin.json"],
                "remove": {"rules": ["Darkvision"], "senses": {"kinds": ["darkvision"]}},
            },
        },
    )
    assert loader.load("blind_goblin.json") == {
        "rules": [{"name": "Nimble Escape"}],
        "senses": {"kinds": ["smell"]},
    }


@pytest.mark.parametrize(
    ("remove", "message"),
    [
        ({"rules": ["Pack Tactics"]}, r"rules: removed, but nothing gave \['Pack Tactics'\]"),
        ({"senses": ["darkvision"]}, "senses: removed, but nothing gave it"),
        ({"rules": {"name": "Nimble Escape"}}, "rules: remove a list's items by name"),
    ],
)
def test_remove_refuses_what_no_parent_gave(
    tmp_path: pathlib.Path, remove: dict[str, object], message: str
) -> None:
    """A removal that matches nothing is most likely a misspelling, so it's an error."""
    loader = write_files(
        tmp_path,
        {
            "goblin.json": {"rules": ["Nimble Escape"]},
            "other.json": {"inherits": ["goblin.json"], "remove": remove},
        },
    )
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        loader.load("other.json")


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


def test_a_schema_inherits_its_parents_fields_and_requirements() -> None:
    """Shield's schema starts from the reaction option's: it needs the parent's name and its own
    setting, and keeps the parent's refusal of fields it doesn't list."""
    shield = base.lib.datafiles.merged_schemas(base.lib.datafiles.Loader(ROOT), SCHEMAS)["shield"]
    assert shield["required"] == ["name", "use_when_hit"]
    assert shield["additionalProperties"] is False


def test_a_file_is_read_as_its_schemas_dataclass_with_inherited_values() -> None:
    """Echo House's attack rules give only what they change; the rest comes from the book's."""
    rules = base_data_files().load_as(
        "echo/datafiles/rules/attack_rules.json", generated.base.attack_rules.AttackRules
    )
    assert rules == generated.base.attack_rules.AttackRules(
        ties_hit=False, critical_from=20, natural_one_misses=True, critical_fumbles=True
    )


def test_a_file_is_refused_as_another_schemas_dataclass() -> None:
    """A unit file can't be read as attack rules, even where a dataclass would take it."""
    message = "names the unit schema, not attack_rules"
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        base_data_files().load_as(
            "base/test/datafiles/swordsman.json", generated.base.attack_rules.AttackRules
        )


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"hit_point_maximum": 20}, "file.json: \\(the file\\): 'name' is a required property"),
        ({"name": "goblin", "hit_point_maximum": 0}, "file.json: hit_point_maximum: 0 is less"),
        ({"name": "goblin", "hit_point_maximum": 7, "reactions": [{"name": "Shield"}]},
         "file.json: reactions/0: .* is not valid under any of the given schemas"),
        ({"schema": "goblin"}, "file.json: no schema called 'goblin'"),
    ],
)
def test_a_file_that_fails_its_schema_is_named_with_the_field(
    tmp_path: pathlib.Path, values: dict[str, object], message: str
) -> None:
    """A unit that inherits base's defaults but leaves out its name, gives too few hit points, or
    a reaction without its setting, fails with the file and the field named; so does a file
    naming a schema there isn't."""
    (tmp_path / "base/datafiles/units").mkdir(parents=True)
    (tmp_path / "base/datafiles/units/unit.json").write_text(
        (ROOT / "base/datafiles/units/unit.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    write_files(tmp_path, {"file.json": {"inherits": ["base/datafiles/units/unit.json"], **values}})
    schemas = base.lib.datafiles.merged_schemas(base.lib.datafiles.Loader(ROOT), SCHEMAS)
    data_files = base.lib.datafiles.DataFiles(base.lib.datafiles.Loader(tmp_path), schemas)
    with pytest.raises(base.lib.datafiles.DataFileError, match=message):
        data_files.load_as("file.json", generated.base.unit.Unit)
