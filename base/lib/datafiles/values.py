"""What every part of reading data files shares (base/docs/design/data_files.md): the shape of a
JSON value, the error a bad file raises, the keys the loader reads itself, and the checks that a
value read from a file is the kind it should be."""

import pathlib

type JsonValue = None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]

# The keys the loader reads itself, rather than the schemas. `inherits`, `remove`, `replace` and
# `abstract` belong to the one file or object that has them; `schema` joins down the line like any
# other list (section 2).
INHERITS = "inherits"
REMOVE = "remove"
REPLACE = "replace"
ABSTRACT = "abstract"
SCHEMA = "schema"
OWN_KEYS = frozenset({INHERITS, REMOVE, REPLACE, ABSTRACT})
LOADER_KEYS = OWN_KEYS | {SCHEMA}


class DataFileError(Exception):
    """A data file or schema file that can't be read, merged, checked or made into an object. The
    message names the file and, where there is one, the field, such as
    `base/datafiles/classes/sorcerer.json/hit_die`."""


def as_object(value: JsonValue, field: str) -> JsonObject:
    """value, once it's sure it is an object; field says where it is, for the message."""
    if not isinstance(value, dict):
        raise DataFileError(f"{field}: give an object")
    return value


def as_list(value: JsonValue, field: str) -> list[JsonValue]:
    """value, once it's sure it is a list; field says where it is, for the message."""
    if not isinstance(value, list):
        raise DataFileError(f"{field}: give a list")
    return value


def as_names(value: JsonValue, field: str) -> list[str]:
    """value, once it's sure it is a list of strings, such as paths or names; field says where it
    is, for the message."""
    names = as_list(value, field)
    strings = [each for each in names if isinstance(each, str)]
    if len(strings) != len(names):
        raise DataFileError(f"{field}: give a list of strings")
    return strings


def is_schema_file(name: str) -> bool:
    """True for a plain JSON Schema file, which lives in a `schemas` folder, rather than a data
    file."""
    return "schemas" in pathlib.PurePosixPath(name).parent.parts


def file_of(reference: str) -> str:
    """The file a `$ref` points into, without the part after `#` that points inside it, so
    `base/datafiles/schemas/controller.json#/properties/keeps_distance_feet` is the controller
    schema file."""
    return reference.split("#", 1)[0]


def is_local_reference(reference: str) -> bool:
    """True for a `$ref` that points inside the schema it's in, like `#/$defs/positive`, rather
    than at a file."""
    return reference.startswith("#")


def pointed_at(document: JsonValue, reference: str, field: str) -> JsonValue:
    """The part of document that the part of a `$ref` after `#` points at, a JSON pointer like
    `#/properties/speeds`; all of document when there's no `#`.

    Arguments:
        document: the schema file the `$ref` points into.
        reference: the `$ref`.
        field: where the `$ref` is, for the message if it points at nothing.
    """
    _, _, pointer = reference.partition("#")
    result = document
    for part in [each for each in pointer.split("/") if each]:
        key = part.replace("~1", "/").replace("~0", "~")
        try:
            result = as_object(result, field)[key]
        except KeyError as error:
            raise DataFileError(f"{field}: {reference} points at nothing") from error
    return result


def class_name(name: str) -> str:
    """The name of the class generated for the data file at name: its file name in capitalized
    words, so mixins/full_caster.json makes FullCaster."""
    stem = pathlib.PurePosixPath(name).stem
    return "".join(word.capitalize() for word in stem.split("_"))


def without_loader_keys(value: JsonValue) -> JsonValue:
    """value as the schemas and the classes see it: without the loader's own keys in any object
    inside it, at any depth."""
    result: JsonValue
    if isinstance(value, dict):
        result = {
            key: without_loader_keys(item)
            for key, item in value.items()
            if key not in LOADER_KEYS
        }
    elif isinstance(value, list):
        result = [without_loader_keys(item) for item in value]
    else:
        result = value
    return result
