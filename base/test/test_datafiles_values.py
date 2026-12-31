"""Tests of base/lib/datafiles/values.py: the checks that a value is the kind it should be, telling
schema files from data files, the name of a file's class, and taking the loader's keys out."""

import collections.abc

import pytest

import base.lib.datafiles.values

type JsonValue = base.lib.datafiles.values.JsonValue
type Narrowing = collections.abc.Callable[[JsonValue, str], object]

pytestmark = [pytest.mark.datafiles]


@pytest.mark.parametrize(
    ("check", "value", "message"),
    [
        (base.lib.datafiles.values.as_object, [1], "f.json/x: give an object"),
        (base.lib.datafiles.values.as_list, {"a": 1}, "f.json/x: give a list"),
        (base.lib.datafiles.values.as_names, "a.json", "f.json/x: give a list"),
        (base.lib.datafiles.values.as_names, ["a.json", 3], "f.json/x: give a list of strings"),
    ],
)
def test_narrowing_names_the_field_of_the_wrong_kind(
    check: Narrowing, value: JsonValue, message: str
) -> None:
    """Each check refuses a value of the wrong kind, naming where it is."""
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        check(value, "f.json/x")


@pytest.mark.parametrize(
    ("check", "value"),
    [
        (base.lib.datafiles.values.as_object, {"a": 1}),
        (base.lib.datafiles.values.as_list, [1, "a"]),
        (base.lib.datafiles.values.as_names, ["a.json", "b.json"]),
    ],
)
def test_narrowing_hands_back_a_value_of_the_right_kind(
    check: Narrowing, value: JsonValue
) -> None:
    """A value of the right kind comes back as it is."""
    assert check(value, "f.json/x") == value


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("base/datafiles/schemas/level.json", True),
        ("echo/datafiles/schemas/house.json", True),
        ("base/datafiles/mixins/level.json", False),
        ("base/datafiles/mixins/schemas_of_old.json", False),
    ],
)
def test_is_schema_file_goes_by_the_schemas_folder(name: str, expected: bool) -> None:
    """Only a file inside a folder called schemas is a schema file."""
    assert base.lib.datafiles.values.is_schema_file(name) is expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("base/datafiles/mixins/full_caster.json", "FullCaster"),
        ("base/datafiles/classes/sorcerer.json", "Sorcerer"),
    ],
)
def test_class_name_capitalizes_each_word_of_the_file_name(name: str, expected: str) -> None:
    """The folder plays no part in the name."""
    assert base.lib.datafiles.values.class_name(name) == expected


def test_without_loader_keys_takes_them_out_at_every_depth() -> None:
    """The loader's keys go from the top object, from objects inside it and from objects in its
    lists; the rest stays."""
    value: JsonValue = {
        "schema": ["s.json"],
        "abstract": True,
        "name": "Iver",
        "levels": [{"inherits": ["sorcerer.json"], "remove": {}, "choices": {"replace": True}}],
    }
    assert base.lib.datafiles.values.without_loader_keys(value) == {
        "name": "Iver",
        "levels": [{"choices": {}}],
    }


@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        ("base/datafiles/schemas/controller.json", "base/datafiles/schemas/controller.json"),
        ("base/datafiles/schemas/controller.json#/properties/x",
         "base/datafiles/schemas/controller.json"),
    ],
)
def test_file_of_drops_the_part_after_the_hash(reference: str, expected: str) -> None:
    """A `$ref` to a whole file is the file itself."""
    assert base.lib.datafiles.values.file_of(reference) == expected


@pytest.mark.parametrize(
    ("reference", "expected"),
    [("#/$defs/positive", True), ("base/datafiles/schemas/a.json#/x", False), ("a.json", False)],
)
def test_is_local_reference_is_true_only_for_a_ref_starting_with_a_hash(
    reference: str, expected: bool
) -> None:
    """Only a `$ref` with no file before its `#` points inside its own schema."""
    assert base.lib.datafiles.values.is_local_reference(reference) is expected


@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        ("a.json", {"$defs": {"positive": {"minimum": 1}, "a/b": 2}}),
        ("#/$defs/positive", {"minimum": 1}),
        ("a.json#/$defs/a~1b", 2),
    ],
)
def test_pointed_at_follows_the_pointer_after_the_hash(reference: str, expected: JsonValue) -> None:
    """No pointer gives the whole document; `~1` in a pointer stands for `/`."""
    document: JsonValue = {"$defs": {"positive": {"minimum": 1}, "a/b": 2}}
    assert base.lib.datafiles.values.pointed_at(document, reference, "s.json") == expected


def test_pointed_at_names_a_pointer_to_nothing() -> None:
    """A pointer past what the document holds is named with the field it's in."""
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match="s.json: #/[$]defs/missing points at"
    ):
        base.lib.datafiles.values.pointed_at({"$defs": {}}, "#/$defs/missing", "s.json")
