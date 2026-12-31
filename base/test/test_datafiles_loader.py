"""Tests of base/lib/datafiles/loader.py: reading files, lining up a file's ancestors, merging along
that line with each file's `remove`, and merging the objects inside a file that inherit. Each test
reads small files it writes itself."""

import pathlib

import pytest

import base.lib.datafiles.loader
import base.lib.datafiles.values
import base.test.building

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject

pytestmark = [pytest.mark.datafiles]


def loader_for(folder: pathlib.Path, files: dict[str, object]) -> base.lib.datafiles.loader.Loader:
    """A loader reading these files, written into folder."""
    base.test.building.write_files(folder, files)
    return base.lib.datafiles.loader.Loader(folder)


@pytest.mark.parametrize(
    ("values", "expected"), [({}, []), ({"inherits": ["a.json", "b.json"]}, ["a.json", "b.json"])]
)
def test_parents_of_reads_the_inherits_list(values: JsonObject, expected: list[str]) -> None:
    """A file with no `inherits` has no parents."""
    assert base.lib.datafiles.loader.parents_of(values, "f.json") == expected


@pytest.mark.parametrize(
    ("parents", "message"),
    [("a.json", "give a list of paths"), ([3], "give a list of strings")],
)
def test_parents_of_refuses_anything_but_a_list_of_paths(parents: JsonValue, message: str) -> None:
    """A string in place of a list would otherwise be read a letter at a time."""
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match=f"f.json/inherits: {message}"
    ):
        base.lib.datafiles.loader.parents_of({"inherits": parents}, "f.json")


@pytest.mark.parametrize(
    ("values", "expected"), [({}, {}), ({"remove": {"rules": ["x"]}}, {"rules": ["x"]})]
)
def test_removal_of_reads_the_remove_object(values: JsonObject, expected: JsonObject) -> None:
    """A file with no `remove` takes nothing away."""
    assert base.lib.datafiles.loader.removal_of(values, "f.json") == expected


def test_removal_of_refuses_a_remove_that_is_not_an_object() -> None:
    """`remove` has the same shape as the values, so it's an object."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match="f.json/remove: give an"):
        base.lib.datafiles.loader.removal_of({"remove": ["languages"]}, "f.json")


def test_own_values_drops_the_keys_that_belong_to_one_file() -> None:
    """`schema` is inherited like any list, so it stays."""
    values: JsonObject = {
        "inherits": [],
        "remove": {},
        "replace": True,
        "abstract": True,
        "schema": ["s.json"],
        "speed": 30,
    }
    assert base.lib.datafiles.loader.own_values(values) == {"schema": ["s.json"], "speed": 30}


def test_read_reads_each_file_once_and_hands_out_copies(tmp_path: pathlib.Path) -> None:
    """Changing what one read gave changes neither the file nor the next read, and the file is
    read from disk once."""
    loader = loader_for(tmp_path, {"f.json": {"rules": ["a"]}})
    first = loader.read("f.json")
    first["rules"] = ["changed"]
    (tmp_path / "f.json").unlink()
    assert loader.read("f.json") == {"rules": ["a"]}


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({}, "f.json: .*No such file"),
        ({"f.json": ["not", "an", "object"]}, "f.json: a data file holds one object"),
    ],
)
def test_read_names_a_file_it_cant_read(
    tmp_path: pathlib.Path, files: dict[str, object], message: str
) -> None:
    """A missing file and a file that isn't one object are named."""
    loader = loader_for(tmp_path, files)
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        loader.read("f.json")


def test_read_names_a_file_that_is_not_json(tmp_path: pathlib.Path) -> None:
    """A file JSON can't read is named, with where it went wrong."""
    (tmp_path / "f.json").write_text("{", encoding="utf-8")
    loader = base.lib.datafiles.loader.Loader(tmp_path)
    with pytest.raises(base.lib.datafiles.values.DataFileError, match="f.json: Expecting"):
        loader.read("f.json")


def test_is_abstract_belongs_to_the_file_alone(tmp_path: pathlib.Path) -> None:
    """A file that inherits an abstract one isn't abstract itself."""
    loader = loader_for(
        tmp_path, {"level.json": {"abstract": True}, "sorcerer.json": {"inherits": ["level.json"]}}
    )
    assert loader.is_abstract("level.json")
    assert not loader.is_abstract("sorcerer.json")


def test_ancestors_puts_each_file_once_after_its_own_ancestors(tmp_path: pathlib.Path) -> None:
    """Both parents start from creature, which comes once, before either of them."""
    loader = loader_for(
        tmp_path,
        {
            "creature.json": {},
            "goblin.json": {"inherits": ["creature.json"]},
            "undead.json": {"inherits": ["creature.json"]},
        },
    )
    assert loader.ancestors(["goblin.json", "undead.json"], ()) == [
        "creature.json",
        "goblin.json",
        "undead.json",
    ]


def test_ancestors_names_a_loop_with_the_files_it_goes_through(tmp_path: pathlib.Path) -> None:
    """A loop two files long is named, however far down it starts."""
    loader = loader_for(
        tmp_path, {"a.json": {"inherits": ["b.json"]}, "b.json": {"inherits": ["a.json"]}}
    )
    with pytest.raises(
        base.lib.datafiles.values.DataFileError,
        match=r"a.json: inherits from itself through \['top.json', 'a.json', 'b.json'\]",
    ):
        loader.ancestors(["a.json"], ("top.json",))


def test_inherited_merges_the_parents_in_their_order(tmp_path: pathlib.Path) -> None:
    """The second parent's plain values win over the first's, and lists join in the parents'
    order. The file's own values play no part."""
    loader = loader_for(
        tmp_path,
        {
            "goblin.json": {"type": "humanoid", "rules": ["Nimble Escape"]},
            "undead.json": {"type": "undead", "rules": ["Undead Fortitude"]},
        },
    )
    values: JsonObject = {"inherits": ["goblin.json", "undead.json"], "speed": 25}
    assert loader.inherited(values, "f.json", ("f.json",)) == {
        "type": "undead",
        "rules": ["Nimble Escape", "Undead Fortitude"],
    }


@pytest.mark.parametrize(
    ("before", "expected"),
    [([], False), (["d.json", "a.json"], True), (["d.json", "other.json"], False)],
)
def test_shares_ancestor_finds_a_sibling_with_a_common_ancestor(
    tmp_path: pathlib.Path, before: list[str], expected: bool
) -> None:
    """b.json inherits d.json; a.json does too, so it shares d. d.json itself is b's own
    ancestor, and other.json shares nothing."""
    loader = loader_for(
        tmp_path,
        {
            "d.json": {},
            "a.json": {"inherits": ["d.json"]},
            "other.json": {},
        },
    )
    values: JsonObject = {"inherits": ["d.json"]}
    assert loader.shares_ancestor(values, "b.json", ("f.json", "b.json"), before) is expected


def test_merged_over_takes_away_before_merging(tmp_path: pathlib.Path) -> None:
    """The file takes away what its own parent gave, then adds its own."""
    loader = loader_for(tmp_path, {"goblin.json": {"rules": ["Nimble Escape"]}})
    values: JsonObject = {
        "inherits": ["goblin.json"],
        "remove": {"rules": ["Nimble Escape"]},
        "rules": ["Undead Fortitude"],
    }
    merged: JsonObject = {"rules": ["Nimble Escape"], "speed": 30}
    assert loader.merged_over(merged, values, "zombie.json", ("zombie.json",), []) == {
        "rules": ["Undead Fortitude"],
        "speed": 30,
    }


def test_combined_puts_the_file_over_what_it_inherits(tmp_path: pathlib.Path) -> None:
    """The file's own values win, its `remove` takes away what its parent gave, and the keys
    that belong to it alone are gone."""
    loader = loader_for(tmp_path, {"goblin.json": {"speed": 30, "rules": ["Nimble Escape"]}})
    values: JsonObject = {
        "inherits": ["goblin.json"],
        "abstract": True,
        "remove": {"rules": ["Nimble Escape"]},
        "speed": 25,
    }
    assert loader.combined(values, "f.json", ("f.json",)) == {"speed": 25, "rules": []}


def test_resolve_combines_inheriting_objects_at_any_depth(tmp_path: pathlib.Path) -> None:
    """An object in a list inside an object is combined, and keeps its `inherits`; one that
    doesn't inherit stays as it is."""
    loader = loader_for(tmp_path, {"sorcerer.json": {"hit_die": 6, "spells": []}})
    value: JsonValue = {
        "plain": {"a": 1},
        "levels": [{"inherits": ["sorcerer.json"], "spells": ["Sleep"]}],
    }
    assert loader.resolve(value, "iver.json", ("iver.json",)) == {
        "plain": {"a": 1},
        "levels": [{"inherits": ["sorcerer.json"], "hit_die": 6, "spells": ["Sleep"]}],
    }


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"a.json": {"child": {"inherits": ["a.json"]}}},
         r"a.json: inherits from itself through \['a.json'\]"),
        ({"a.json": {"child": {"inherits": ["b.json"]}},
          "b.json": {"child": {"inherits": ["a.json"]}}},
         r"a.json: inherits from itself through \['a.json', 'b.json'\]"),
    ],
)
def test_resolve_names_an_object_that_inherits_a_file_it_is_inside(
    tmp_path: pathlib.Path, files: dict[str, object], message: str
) -> None:
    """An object inheriting the file it's in, or two files whose objects inherit each other,
    would merge without end; each is named as a loop."""
    loader = loader_for(tmp_path, files)
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        loader.resolve(loader.read("a.json"), "a.json", ("a.json",))


def test_load_merges_a_file_two_parents_share_once(tmp_path: pathlib.Path) -> None:
    """Creature's list would come twice if each parent brought its own copy."""
    loader = loader_for(
        tmp_path,
        {
            "creature.json": {"rules": ["Opportunity Attack"]},
            "goblin.json": {"inherits": ["creature.json"], "rules": ["Nimble Escape"]},
            "undead.json": {"inherits": ["creature.json"], "rules": ["Undead Fortitude"]},
            "zombie_goblin.json": {"inherits": ["goblin.json", "undead.json"]},
        },
    )
    assert loader.load("zombie_goblin.json")["rules"] == [
        "Opportunity Attack",
        "Nimble Escape",
        "Undead Fortitude",
    ]


def test_load_lets_a_parent_remove_only_what_its_own_ancestors_gave(tmp_path: pathlib.Path) -> None:
    """undead.json comes after goblin.json on the line, but goblin isn't its ancestor, so it
    can't take goblin's Nimble Escape."""
    loader = loader_for(
        tmp_path,
        {
            "goblin.json": {"rules": ["Nimble Escape"]},
            "undead.json": {"remove": {"rules": ["Nimble Escape"]}},
            "zombie_goblin.json": {"inherits": ["goblin.json", "undead.json"]},
        },
    )
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match="undead.json/rules: removed, but no"
    ):
        loader.load("zombie_goblin.json")


def test_load_refuses_an_unclear_removal_in_a_diamond(tmp_path: pathlib.Path) -> None:
    """a.json and b.json both inherit d.json, and a.json gives an x of its own after d's, so the
    last x isn't the one b.json's ancestors gave."""
    loader = loader_for(
        tmp_path,
        {
            "d.json": {"rules": ["x"]},
            "a.json": {"inherits": ["d.json"], "rules": ["x"]},
            "b.json": {"inherits": ["d.json"], "remove": {"rules": ["x"]}},
            "f.json": {"inherits": ["a.json", "b.json"]},
        },
    )
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match="b.json/rules: removed 'x', but a parent"
    ):
        loader.load("f.json")


def test_load_swaps_in_an_inline_object_that_replaces_its_parents(tmp_path: pathlib.Path) -> None:
    """Without `replace`, the two objects' `inherits` lists would join, giving the panther's
    attack two parents."""
    loader = loader_for(
        tmp_path,
        {
            "unarmed_strike.json": {"damage": 1},
            "claw.json": {"damage": 4},
            "creature.json": {"attack": {"inherits": ["unarmed_strike.json"]}},
            "panther.json": {
                "inherits": ["creature.json"],
                "attack": {"inherits": ["claw.json"], "replace": True},
            },
        },
    )
    assert loader.load("panther.json") == {"attack": {"inherits": ["claw.json"], "damage": 4}}
