"""Turning a checked, merged data file into an object of the class generated for it
(base/docs/design/data_files.md, section 2). Each class is a frozen dataclass, and every list in
it becomes a tuple and every object a frozendict, so nothing made from a data file can change. An
object inside the file that inherits, like an entry in a stack, becomes an object of its parent's
class, which must be the class its field asks for or one of its subclasses: a Sorcerer level fits
where a Level is asked for.
"""

import collections.abc
import dataclasses
import importlib
import inspect
import pathlib
import types
import typing

import base.lib.datafiles.checker
import base.lib.datafiles.loader
import base.lib.datafiles.values
import base.lib.generated

if typing.TYPE_CHECKING:
    import _typeshed

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject


def frozen(value: object) -> object:
    """value with every list in it made a tuple and every dict a frozendict, at any depth."""
    result: object
    if isinstance(value, list):
        result = tuple(frozen(item) for item in value)
    elif isinstance(value, dict):
        result = frozendict({key: frozen(item) for key, item in value.items()})
    else:
        result = value
    return result


def freeze_fields(made: _typeshed.DataclassInstance) -> None:
    """Make every list and dict in made's fields a tuple or a frozendict. Each generated class
    calls it after `__init__`, so an object made with its class's defaults, which are written as
    lists and dicts, can't be changed either. made is frozen, so this goes around its
    `__setattr__`, once, while it's being made."""
    for each in dataclasses.fields(made):
        object.__setattr__(made, each.name, frozen(getattr(made, each.name)))


def class_of(name: str) -> type:
    """The class generated for the data file at name, from its folder's package:
    base/datafiles/classes/sorcerer.json's is generated.base.datafiles.classes.Sorcerer."""
    folder = pathlib.PurePosixPath(name).parent.parts
    try:
        module = importlib.import_module(".".join([base.lib.generated.PACKAGE, *folder]))
        kind: type = getattr(module, base.lib.datafiles.values.class_name(name))
    except (ModuleNotFoundError, AttributeError) as error:
        raise base.lib.datafiles.values.DataFileError(
            f"{name}: no class built for it; build the classes first"
        ) from error
    return kind


def unaliased(hint: object) -> object:
    """hint with any type alias looked through, at any depth of alias, so a field typed with the
    generator's `type KeepsDistanceFeet = int` is an int."""
    result = hint
    while isinstance(result, typing.TypeAliasType):
        result = result.__value__
    return result


def is_built(hint: object) -> bool:
    """True for a type that convert builds something for: a generated class, a list or a map. A
    plain value, such as a word in a list of names, passes through as it is."""
    hint = unaliased(hint)
    origin = typing.get_origin(hint)
    return (isinstance(hint, type) and dataclasses.is_dataclass(hint)) or origin in (
        collections.abc.Sequence,
        collections.abc.Mapping,
    )


def convert(hint: object, value: JsonValue, field: str) -> object:
    """value made into what a field's type hint asks for: an object of a generated class, a tuple
    for a list or a frozendict for an object, each with its own items converted in turn.

    Arguments:
        hint: the field's type, as the generated class gives it.
        value: the field's merged value.
        field: where the value is, for the messages.
    """
    hint = unaliased(hint)
    origin = typing.get_origin(hint)
    arguments = typing.get_args(hint)
    result: object
    if origin is types.UnionType:
        kinds = [each for each in arguments if each is not types.NoneType]
        if len(kinds) > 1 and any(is_built(each) for each in kinds):
            raise base.lib.datafiles.values.DataFileError(
                f"{field}: can't tell which of {hint} to make"
            )
        result = None if value is None else convert(kinds[0], value, field)
    elif isinstance(value, dict) and base.lib.datafiles.values.INHERITS in value:
        result = make_inheriting(hint, value, field)
    elif isinstance(hint, type) and dataclasses.is_dataclass(hint):
        result = make(hint, base.lib.datafiles.values.as_object(value, field), field)
    elif origin is collections.abc.Sequence:
        result = tuple(
            convert(arguments[0], item, f"{field}/{index}")
            for index, item in enumerate(base.lib.datafiles.values.as_list(value, field))
        )
    elif origin is collections.abc.Mapping:
        result = frozendict(
            {
                key: convert(arguments[1], item, f"{field}/{key}")
                for key, item in base.lib.datafiles.values.as_object(value, field).items()
            }
        )
    else:
        result = value
    return result


def make(kind: type, values: JsonObject, field: str) -> object:
    """An object of kind, a generated class, made from merged values.

    Arguments:
        kind: the class to make.
        values: its merged values, each converted by its field's type. The loader's own keys
            are left out, since they aren't fields.
        field: where the values are, for the messages.
    """
    hints = typing.get_type_hints(kind)
    given = base.lib.datafiles.values.as_object(
        base.lib.datafiles.values.without_loader_keys(values), field
    )
    unknown = [key for key in given if key not in hints]
    if unknown:
        raise base.lib.datafiles.values.DataFileError(
            f"{field}: {kind.__name__} has no field {unknown}"
        )
    arguments = {
        key: convert(hints[key], values[key], f"{field}/{key}") for key in given
    }
    try:
        made: object = kind(**arguments)
    except TypeError as error:
        raise base.lib.datafiles.values.DataFileError(f"{field}: {error}") from error
    return made


def make_inheriting(hint: object, value: JsonObject, field: str) -> object:
    """An object of the class of the one file value inherits, which must be the class hint asks
    for or one of its subclasses.

    Arguments:
        hint: the type the field asks for.
        value: the merged object, which keeps its `inherits`.
        field: where it is, for the messages.
    """
    parents = base.lib.datafiles.loader.parents_of(value, field)
    if len(parents) != 1:
        raise base.lib.datafiles.values.DataFileError(
            f"{field}: an object inheriting several files isn't supported yet"
        )
    kind = class_of(parents[0])
    if inspect.isabstract(kind):
        raise base.lib.datafiles.values.DataFileError(
            f"{field}: {parents[0]} is abstract, so nothing can be made of it alone; inherit a "
            "file that inherits it, such as base/datafiles/default_monsters/goblin.json"
        )
    if not (isinstance(hint, type) and issubclass(kind, hint)):
        raise base.lib.datafiles.values.DataFileError(f"{field}: {kind.__name__} isn't a {hint}")
    return make(kind, value, field)


def build(checker: base.lib.datafiles.checker.Checker, name: str) -> object:
    """An object of the class generated for the data file at name, made from its checked, merged
    values.

    Arguments:
        checker: reads, merges and checks the file.
        name: the data file, by its path from the repo's top folder.
    """
    return make(class_of(name), checker.check(name), name)
