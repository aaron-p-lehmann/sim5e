"""Tests of base/lib/datafiles/checker.py: following `$ref`s by their paths from the top folder,
checking a merged file and the objects inside it against the schemas they name, and finding the
fields no schema lists. Each test reads small files it writes itself."""

import pathlib

import pytest

import base.lib.datafiles.checker
import base.lib.datafiles.loader
import base.lib.datafiles.values
import base.test.building

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject

pytestmark = [pytest.mark.datafiles]

LEVEL_SCHEMA = "base/datafiles/schemas/level.json"
LEVEL = "base/datafiles/mixins/level.json"
CHARACTER = "base/datafiles/mixins/character.json"

# A level that needs a hit die and a list of spells, and a character with a stack of levels.
FILES: dict[str, object] = {
    LEVEL_SCHEMA: {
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
        "properties": {"levels": {"type": "array", "items": {"$ref": LEVEL}}},
    },
    LEVEL: {"abstract": True, "schema": [LEVEL_SCHEMA], "spells": []},
    CHARACTER: {
        "abstract": True,
        "schema": ["base/datafiles/schemas/character.json"],
        "levels": [],
    },
    "sorcerer.json": {"inherits": [LEVEL], "hit_die": 6},
}


def checker_for(
    folder: pathlib.Path, files: dict[str, object]
) -> base.lib.datafiles.checker.Checker:
    """A checker reading these files, written into folder."""
    base.test.building.write_files(folder, files)
    return base.lib.datafiles.checker.Checker(base.lib.datafiles.loader.Loader(folder))


@pytest.mark.parametrize(
    ("values", "expected"), [({}, []), ({"schema": ["a.json", "b.json"]}, ["a.json", "b.json"])]
)
def test_schemas_of_reads_the_schema_list(values: JsonObject, expected: list[str]) -> None:
    """A file that names no schema has none."""
    assert base.lib.datafiles.checker.schemas_of(values, "f.json") == expected


def test_all_of_asks_for_every_schema() -> None:
    """Each name becomes one `$ref`, in order."""
    assert base.lib.datafiles.checker.all_of(["a.json", "b.json"]) == {
        "allOf": [{"$ref": "a.json"}, {"$ref": "b.json"}]
    }


def test_references_in_lists_every_ref_path_at_any_depth() -> None:
    """`$ref`s inside objects and lists are found; a key merely holding the text isn't one, and
    a `$ref` inside the same schema names no file."""
    schema: JsonValue = {
        "items": {"$ref": "a.json"},
        "anyOf": [{"$ref": "b.json"}, {"title": "$ref"}, {"$ref": "#/$defs/positive"}],
    }
    assert sorted(base.lib.datafiles.checker.references_in(schema)) == ["a.json", "b.json"]


def test_with_scheme_marks_every_ref_and_nothing_else() -> None:
    """Only `$ref` values to a file get the scheme; one inside the same schema stays as it is."""
    schema: JsonValue = {
        "items": {"$ref": "a.json"},
        "anyOf": [{"$ref": "b.json"}, {"$ref": "#/$defs/positive"}],
        "x": "c",
    }
    assert base.lib.datafiles.checker.with_scheme(schema) == {
        "items": {"$ref": "sim5e:a.json"},
        "anyOf": [{"$ref": "sim5e:b.json"}, {"$ref": "#/$defs/positive"}],
        "x": "c",
    }


def test_inheriting_objects_finds_each_with_where_it_is() -> None:
    """An object that inherits is found in an object and in a list, outer before inner."""
    value: JsonValue = {
        "levels": [{"inherits": ["s.json"], "pet": {"inherits": ["cat.json"]}}],
        "plain": {"a": 1},
    }
    assert base.lib.datafiles.checker.inheriting_objects(value, "iver.json") == [
        ("iver.json/levels/0", {"inherits": ["s.json"], "pet": {"inherits": ["cat.json"]}}),
        ("iver.json/levels/0/pet", {"inherits": ["cat.json"]}),
    ]


def test_schema_of_reads_a_schema_file_or_asks_for_a_data_files_schemas(
    tmp_path: pathlib.Path,
) -> None:
    """A schema file is taken as written; a data file's schema asks for what it names."""
    checker = checker_for(tmp_path, FILES)
    assert checker.schema_of("base/datafiles/schemas/spell.json") == {
        "type": "string",
        "minLength": 1,
    }
    assert checker.schema_of(LEVEL) == {"allOf": [{"$ref": LEVEL_SCHEMA}]}


def test_registry_holds_every_schema_the_names_reach(tmp_path: pathlib.Path) -> None:
    """From the character's schema, through the level mixin, to the level and spell schemas."""
    checker = checker_for(tmp_path, FILES)
    registry = checker.registry(["base/datafiles/schemas/character.json"])
    for name in [
        "base/datafiles/schemas/character.json",
        LEVEL,
        LEVEL_SCHEMA,
        "base/datafiles/schemas/spell.json",
    ]:
        assert registry.contents(f"sim5e:{name}") is not None


def test_field_names_takes_in_the_fields_of_all_of(tmp_path: pathlib.Path) -> None:
    """A schema's own fields, an inline allOf part's and a $ref'd schema file's all count."""
    checker = checker_for(
        tmp_path,
        {"base/datafiles/schemas/name.json": {"properties": {"name": {"type": "string"}}}},
    )
    schema: JsonObject = {
        "properties": {"speed": {}},
        "allOf": [{"properties": {"size": {}}}, {"$ref": "base/datafiles/schemas/name.json"}],
    }
    assert checker.field_names(schema, "whole.json") == {"speed", "size", "name"}


def test_field_names_follows_a_ref_to_part_of_a_schema(tmp_path: pathlib.Path) -> None:
    """An allOf part may point at part of another schema file, or of the same one."""
    checker = checker_for(
        tmp_path,
        {
            "base/datafiles/schemas/shared.json": {
                "$defs": {"named": {"properties": {"name": {}}}}
            },
            "base/datafiles/schemas/whole.json": {
                "$defs": {"sized": {"properties": {"size": {}}}},
                "allOf": [
                    {"$ref": "#/$defs/sized"},
                    {"$ref": "base/datafiles/schemas/shared.json#/$defs/named"},
                ],
            },
        },
    )
    whole = checker.loader.read("base/datafiles/schemas/whole.json")
    assert checker.field_names(whole, "base/datafiles/schemas/whole.json") == {"size", "name"}


def test_unknown_fields_names_each_field_no_schema_lists(tmp_path: pathlib.Path) -> None:
    """A misspelled field is named; the loader's own keys aren't fields."""
    checker = checker_for(tmp_path, FILES)
    values: JsonObject = {"schema": [LEVEL_SCHEMA], "inherits": [], "hit_die": 6, "spels": []}
    assert checker.unknown_fields(values, "f.json") == [
        "f.json/spels: no schema it names lists this field"
    ]


def test_problems_skips_required_fields_only_when_asked(tmp_path: pathlib.Path) -> None:
    """An abstract file is checked without the fields it leaves to its children, but a wrong
    value is still a problem."""
    checker = checker_for(tmp_path, FILES)
    values: JsonObject = {"schema": [LEVEL_SCHEMA], "hit_die": 7}
    wrong = "f.json/hit_die: 7 is not one of [6, 8, 10, 12]"
    assert checker.problems(values, "f.json", required=False) == [wrong]
    assert set(checker.problems(values, "f.json", required=True)) == {
        wrong,
        "f.json/: 'spells' is a required property",
    }


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"inherits": [LEVEL]}, "f.json/: 'hit_die' is a required property"),
        ({"inherits": [LEVEL], "hit_die": 7}, "f.json/hit_die: 7 is not one of"),
        ({"inherits": [LEVEL], "hit_die": 6, "spells": [""]}, "f.json/spells/0: '' should be"),
        ({"inherits": [CHARACTER], "levels": [{"hit_die": 6}]},
         "f.json/levels/0: 'spells' is a required property"),
    ],
)
def test_check_names_the_file_and_field_that_fail(
    tmp_path: pathlib.Path, values: JsonObject, message: str
) -> None:
    """A file is checked against the schemas its ancestors name, following `$ref`s to schema
    files and to data files, both written as paths from the top folder."""
    checker = checker_for(tmp_path, {**FILES, "f.json": values})
    with pytest.raises(base.lib.datafiles.values.DataFileError, match=message):
        checker.check("f.json")


def test_check_reports_every_problem_in_inner_objects_once(tmp_path: pathlib.Path) -> None:
    """A level in a character's stack is checked against its own ancestors' schemas as well as
    the character's, so each problem would come up twice, and is listed once."""
    checker = checker_for(
        tmp_path,
        {
            **FILES,
            "iver.json": {
                "inherits": [CHARACTER],
                "levels": [{"inherits": ["sorcerer.json"], "hit_die": 5, "spells": [""]}],
            },
        },
    )
    with pytest.raises(base.lib.datafiles.values.DataFileError) as raised:
        checker.check("iver.json")
    problems = str(raised.value).splitlines()
    assert len(problems) == len(set(problems))
    assert set(problems) == {
        "iver.json/levels/0/hit_die: 5 is not one of [6, 8, 10, 12]",
        "iver.json/levels/0/spells/0: '' should be non-empty",
    }


def test_check_passes_an_abstract_file_without_its_childrens_fields(
    tmp_path: pathlib.Path,
) -> None:
    """The level mixin gives no hit die, which the files that inherit it give, so it passes,
    and comes back merged."""
    checker = checker_for(tmp_path, FILES)
    assert checker.check(LEVEL) == {"schema": [LEVEL_SCHEMA], "spells": []}


def test_check_follows_a_ref_into_another_schemas_field(tmp_path: pathlib.Path) -> None:
    """A field written as a `$ref` to one field of another schema file is checked by that
    field's schema."""
    checker = checker_for(
        tmp_path,
        {
            "base/datafiles/schemas/controller.json": {
                "properties": {"keeps_distance_feet": {"type": "integer", "minimum": 0}}
            },
            "base/datafiles/schemas/settings.json": {
                "properties": {
                    "distance": {
                        "$ref": "base/datafiles/schemas/controller.json"
                        "#/properties/keeps_distance_feet"
                    }
                }
            },
            "f.json": {"schema": ["base/datafiles/schemas/settings.json"], "distance": -5},
        },
    )
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match="f.json/distance: -5 is less than"
    ):
        checker.check("f.json")


def test_check_follows_a_ref_inside_the_same_schema(tmp_path: pathlib.Path) -> None:
    """A `$ref` to the schema's own `$defs` is checked like any other, and the problem names
    the file and the field."""
    checker = checker_for(
        tmp_path,
        {
            "base/datafiles/schemas/counted.json": {
                "$defs": {"positive": {"type": "integer", "minimum": 1}},
                "properties": {"count": {"$ref": "#/$defs/positive"}},
            },
            "f.json": {"schema": ["base/datafiles/schemas/counted.json"], "count": 0},
        },
    )
    with pytest.raises(
        base.lib.datafiles.values.DataFileError, match="f.json/count: 0 is less than the minimum"
    ):
        checker.check("f.json")
