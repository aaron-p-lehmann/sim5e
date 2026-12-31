"""Tests of base/lib/datafiles/merge.py: merging one file's values over another's, `replace`, and
taking away what a file removes."""

import pytest

import base.lib.datafiles.merge
import base.lib.datafiles.values

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject

pytestmark = [pytest.mark.datafiles]


@pytest.mark.parametrize(
    ("value", "expected"),
    [({"replace": True}, True), ({"replace": False}, False), ({"x": 1}, False), ([1], False)],
)
def test_is_replacing_reads_an_objects_replace(value: JsonValue, expected: bool) -> None:
    """Only an object replaces, and only when it says `"replace": true`."""
    assert base.lib.datafiles.merge.is_replacing(value, "f.json/slot") is expected


def test_is_replacing_refuses_a_replace_that_is_not_true_or_false() -> None:
    """A `replace` of "yes" is a slip, not a choice."""
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match="f.json/slot/replace: give true or false"
    ):
        base.lib.datafiles.merge.is_replacing({"replace": "yes"}, "f.json/slot")


def test_without_replace_takes_it_out_at_every_depth() -> None:
    """`replace` goes from every object, in lists too; nothing else does."""
    value: JsonValue = {"replace": True, "a": [{"replace": False, "b": 1}], "c": {"replace": True}}
    assert base.lib.datafiles.merge.without_replace(value, "f.json") == {
        "a": [{"b": 1}],
        "c": {},
    }


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({"pet": {"replace": "yes"}}, "f.json/pet/replace: give true or false"),
        ({"list": [{"replace": 3}]}, "f.json/list/0/replace: give true or false"),
    ],
)
def test_without_replace_refuses_a_replace_that_is_not_true_or_false(
    value: JsonValue, message: str
) -> None:
    """A slip is named wherever the key is taken out, not only where it replaces something."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        base.lib.datafiles.merge.without_replace(value, "f.json")


@pytest.mark.parametrize(
    ("earlier", "later", "message"),
    [
        ({}, {"pet": {"replace": "yes"}}, "f.json/pet/replace: give true or false"),
        ({"list": [1]}, {"list": [{"replace": 3}]}, "f.json/list/1/replace: give true or false"),
    ],
)
def test_merge_refuses_a_bad_replace_on_a_new_key_and_in_a_list(
    earlier: JsonValue, later: JsonValue, message: str
) -> None:
    """A new key and a list item are refused as a key a parent already has is, each named by
    where it ends up."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        base.lib.datafiles.merge.merge(earlier, later, "f.json")


@pytest.mark.parametrize(
    ("earlier", "later", "expected"),
    [
        (1, 2, 2),
        ("humanoid", "undead", "undead"),
        ([1, 2], [3], [1, 2, 3]),
        ({"a": 1, "b": [1]}, {"b": [2], "c": 3}, {"a": 1, "b": [1, 2], "c": 3}),
        ({"a": {"b": 1, "c": 2}}, {"a": {"c": 3}}, {"a": {"b": 1, "c": 3}}),
        (None, {"a": 1}, {"a": 1}),
        (None, [1], [1]),
        ({"a": 1}, None, None),
        ([1], None, None),
    ],
)
def test_merge_follows_the_rule_for_each_kind_of_value(
    earlier: JsonValue, later: JsonValue, expected: JsonValue
) -> None:
    """Plain values: the later wins. Lists join in order. Objects merge key by key. `null` is a
    plain value on either side."""
    assert base.lib.datafiles.merge.merge(earlier, later, "f.json") == expected


def test_merge_lets_an_object_replace_what_was_there() -> None:
    """The later object takes the place of the earlier one whole, and its `replace` is gone,
    as it is from an object that had nothing to replace."""
    earlier: JsonValue = {"slot": {"inherits": ["a.json"], "x": 1}}
    later: JsonValue = {
        "slot": {"replace": True, "inherits": ["b.json"]},
        "new": {"replace": True, "y": 2},
    }
    assert base.lib.datafiles.merge.merge(earlier, later, "f.json") == {
        "slot": {"inherits": ["b.json"]},
        "new": {"y": 2},
    }


def test_merge_drops_a_false_replace_when_it_merges_an_object() -> None:
    """`"replace": false` merges as usual, and the key doesn't end up in the result."""
    earlier: JsonValue = {"slot": {"a": 1}}
    later: JsonValue = {"slot": {"replace": False, "b": 2}}
    assert base.lib.datafiles.merge.merge(earlier, later, "f.json") == {"slot": {"a": 1, "b": 2}}


@pytest.mark.parametrize(
    ("earlier", "later"), [({"rules": []}, {"rules": {}}), ([1], 2), (1, {"a": 1})]
)
def test_merge_refuses_values_of_different_kinds(earlier: JsonValue, later: JsonValue) -> None:
    """An object or a list meeting another kind is a file with the wrong shape."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match="only be merged with"):
        base.lib.datafiles.merge.merge(earlier, later, "f.json")


@pytest.mark.parametrize(
    ("item", "expected"),
    [("darkvision", True), ({"name": "darkvision"}, True), ({"name": "x"}, False), (3, False)],
)
def test_is_named_matches_a_word_or_an_objects_name(item: JsonValue, expected: bool) -> None:
    """A plain word is its own name; an object goes by its `name`."""
    assert base.lib.datafiles.merge.is_named(item, "darkvision") is expected


@pytest.mark.parametrize(
    ("count", "expected"),
    [(0, ["a", "b", {"name": "a"}]), (1, ["a", "b"]), (2, ["b"]), (3, ["b"])],
)
def test_without_last_drops_the_last_matching_items(count: int, expected: list[JsonValue]) -> None:
    """Items are taken from the end, and when none are left to match, the rest stay."""
    items: list[JsonValue] = ["a", "b", {"name": "a"}]
    assert base.lib.datafiles.merge.without_last(items, "a", count) == expected


def test_take_away_removes_items_by_name_and_inside_objects() -> None:
    """A list's items go by name; under an object's key, the removal goes inside it."""
    values: JsonObject = {
        "rules": [{"name": "Nimble Escape"}, {"name": "Bite"}],
        "senses": {"vision": ["darkvision", "blindsight"]},
    }
    remove: JsonObject = {"rules": ["Nimble Escape"], "senses": {"vision": ["darkvision"]}}
    result = base.lib.datafiles.merge.take_away(values, remove, values, "f.json", False)
    assert result == {"rules": [{"name": "Bite"}], "senses": {"vision": ["blindsight"]}}


def test_take_away_leaves_a_copy_a_sibling_parent_gave() -> None:
    """The file's ancestors gave one Bite; a sibling parent gave another, which stays."""
    values: JsonObject = {"rules": ["Bite", "Bite"]}
    result = base.lib.datafiles.merge.take_away(
        values, {"rules": ["Bite"]}, {"rules": ["Bite"]}, "f.json", False
    )
    assert result == {"rules": ["Bite"]}


@pytest.mark.parametrize("remove", [{"rules": ["Bite"]}, {"senses": {"vision": ["Bite"]}}])
def test_take_away_refuses_an_unclear_removal_when_a_sibling_shares_an_ancestor(
    remove: JsonObject,
) -> None:
    """With a shared ancestor, the last Bite may not be the file's own, at any depth."""
    values: JsonObject = {"rules": ["Bite", "Bite"], "senses": {"vision": ["Bite", "Bite"]}}
    given: JsonObject = {"rules": ["Bite"], "senses": {"vision": ["Bite"]}}
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match="removed 'Bite', but a parent beside"
    ):
        base.lib.datafiles.merge.take_away(values, remove, given, "f.json", True)


def test_take_away_allows_a_shared_ancestor_when_the_copies_match() -> None:
    """With as many copies as the file's ancestors gave, every one is the file's own."""
    values: JsonObject = {"rules": ["Bite", "Claw"]}
    result = base.lib.datafiles.merge.take_away(
        values, {"rules": ["Bite"]}, {"rules": ["Bite"]}, "f.json", True
    )
    assert result == {"rules": ["Claw"]}


@pytest.mark.parametrize(
    ("remove", "message"),
    [
        ({"speeds": ["fly"]}, "f.json/speeds: removed, but no ancestor gave it"),
        ({"rules": ["Pounce"]}, "f.json/rules: removed 'Pounce', but no ancestor gave it"),
        ({"rules": {"Bite": []}}, "f.json/rules: remove a list's items by name"),
    ],
)
def test_take_away_refuses_what_no_ancestor_gave(remove: JsonObject, message: str) -> None:
    """A removal of something missing is most likely a misspelling, so it's named."""
    values: JsonObject = {"rules": ["Bite"]}
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        base.lib.datafiles.merge.take_away(values, remove, values, "f.json", False)
