"""Data files: reading one with everything it inherits merged in (base/docs/design/data_files.md,
section 3), checking it against the schemas its abstract ancestors name (section 2), and turning
it into an object of the class generated for it.

A file names the files it inherits from in an `inherits` list, each by its path from the repo's
top folder. The loader lines up every ancestor once, each parent's own ancestors before it, then
merges along that line: each file takes away what its `remove` names, which must be something its
own ancestors gave, then merges its own values over everything merged so far. An object inside a
file can inherit the same way, which is how a stack of levels or of monster types is written.

An abstract file (`"abstract": true`, which isn't inherited) names, in `schema`, the schema files
for the fields it adds. `schema` is a list, so it joins like any other, and a file must meet
every schema its ancestors name."""

import collections.abc
import copy
import dataclasses
import importlib
import inspect
import json
import pathlib
import types
import typing

import jsonschema
import referencing
import referencing.jsonschema

if typing.TYPE_CHECKING:
    import _typeshed

type JsonValue = None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]

# The keys the loader reads itself. `inherits`, `remove` and `abstract` belong to the one file or
# object that has them; `schema` joins down the line like any list.
INHERITS = "inherits"
REMOVE = "remove"
ABSTRACT = "abstract"
SCHEMA = "schema"
REPLACE = "replace"
OWN_KEYS = (INHERITS, REMOVE, ABSTRACT, REPLACE)
LOADER_KEYS = (*OWN_KEYS, SCHEMA)

# Where the classes are generated, as a package: base/datafiles/classes/sorcerer.json's class is
# generated.base.datafiles.classes.sorcerer.Sorcerer.
GENERATED_PACKAGE = "generated"

# Put in front of each `$ref` path when checking, so JSON Schema finds the schema by its path from
# the repo's top folder, as the files write it.
SCHEME = "sim5e:"


class DataFileError(Exception):
    """A data file or schema file that can't be read, merged, checked or made into an object. The
    message names the file and, where there is one, the field."""


def as_object(value: JsonValue, field: str) -> JsonObject:
    """value, once it's sure it is an object."""
    if not isinstance(value, dict):
        raise DataFileError(f"{field}: give an object")
    return value


def as_list(value: JsonValue, field: str) -> list[JsonValue]:
    """value, once it's sure it is a list."""
    if not isinstance(value, list):
        raise DataFileError(f"{field}: give a list")
    return value


def as_names(value: JsonValue, field: str) -> list[str]:
    """value, once it's sure it is a list of strings, such as paths or names."""
    names = as_list(value, field)
    strings = [each for each in names if isinstance(each, str)]
    if len(strings) != len(names):
        raise DataFileError(f"{field}: give a list of strings")
    return strings


def schemas_of(values: JsonObject, field: str) -> list[str]:
    """The schema files a merged file or object names in `schema`."""
    return as_names(values.get(SCHEMA, []), f"{field}/{SCHEMA}")


def is_schema_file(name: str) -> bool:
    """True for a plain JSON Schema file, which lives in a `schemas` folder, rather than a data
    file. A `$ref` to a data file means an object of that data file's class."""
    return "/schemas/" in name


def class_name(name: str) -> str:
    """The class generated for the data file at name: its file name in capitalized words, so
    mixins/full_caster.json makes FullCaster."""
    stem = pathlib.PurePosixPath(name).stem
    return "".join(word.capitalize() for word in stem.split("_"))


def is_replacing(value: JsonValue, field: str) -> bool:
    """True for an object that says `"replace": true`, so it takes the place of what the files
    before it gave under its key rather than merging with it.

    Arguments:
        value: a value inside the file being merged in.
        field: where value is, for the message if its `replace` isn't true or false.
    """
    replace = value.get(REPLACE, False) if isinstance(value, dict) else False
    if not isinstance(replace, bool):
        raise DataFileError(f"{field}/{REPLACE}: give true or false")
    return replace


def without_replace(value: JsonValue) -> JsonValue:
    """value without its `replace`, if it's an object, since that key is the merge's alone."""
    result: JsonValue = value
    if isinstance(value, dict):
        result = {key: item for key, item in value.items() if key != REPLACE}
    return result


def merge(earlier: JsonValue, later: JsonValue, field: str) -> JsonValue:
    """Two values merged, later over earlier, by the rules in data_files.md, section 3: two objects
    key by key, two lists joined in order, anything else the later value. `null` counts as a plain
    value on either side, so a parent's `null` sentinel can give way to an object or a list, and
    the schema decides where `null` is allowed. An object inside later that says `"replace": true`
    takes the place of what earlier has under its key, whole, without its `replace`.

    Arguments:
        earlier: the value so far, from the files merged before.
        later: the value from the next file, which wins where they differ.
        field: where the values are, such as "goblin.json/speeds", for the message if an object
            or a list meets something of another kind, which no rule merges.
    """
    result: JsonValue
    if isinstance(earlier, dict) and isinstance(later, dict):
        result = dict(earlier)
        for key, value in later.items():
            if is_replacing(value, f"{field}/{key}"):
                result[key] = without_replace(value)
            elif key in result:
                result[key] = merge(result[key], without_replace(value), f"{field}/{key}")
            else:
                result[key] = value
    elif isinstance(earlier, list) and isinstance(later, list):
        result = earlier + later
    elif earlier is None or later is None:
        result = later
    elif isinstance(earlier, (dict, list)) or isinstance(later, (dict, list)):
        raise DataFileError(f"{field}: an object or a list can only be merged with its own kind")
    else:
        result = later
    return result


def is_named(item: JsonValue, name: str) -> bool:
    """True if a list item is this name, or an object whose `name` is this name."""
    return item == name or (isinstance(item, dict) and item.get("name") == name)


def check_given(given: JsonObject, remove: JsonObject, field: str) -> None:
    """Raise unless everything remove names is in given, what the file's own ancestors gave
    (data_files.md, section 3, rule 4). A name none of them gave is most likely a misspelling, or
    a file reaching into a sibling parent's values.

    Arguments:
        given: the merge of the file's own ancestors, and nothing else on the line.
        remove: the file's `remove`, or the part of it for this object.
        field: where given is, for the message.
    """
    for key, names in remove.items():
        if key not in given:
            raise DataFileError(f"{field}/{key}: removed, but no ancestor gave it")
        current = given[key]
        if isinstance(names, dict) and isinstance(current, dict):
            check_given(current, names, f"{field}/{key}")
        elif isinstance(names, list) and isinstance(current, list):
            wanted = as_names(names, f"{field}/{key}")
            missing = [name for name in wanted if not any(is_named(item, name) for item in current)]
            if missing:
                raise DataFileError(f"{field}/{key}: removed, but no ancestor gave {missing}")
        else:
            raise DataFileError(
                f"{field}/{key}: remove a list's items by name, or inside an object"
            )


def without_last(items: list[JsonValue], name: str, count: int) -> list[JsonValue]:
    """items without the last count items that are, or are named, name."""
    result = list(items)
    index = len(result) - 1
    while count and index >= 0:
        if is_named(result[index], name):
            del result[index]
            count -= 1
        index -= 1
    return result


def take_away(values: JsonObject, remove: JsonObject, given: JsonObject) -> JsonObject:
    """values with what remove names taken away. remove has the same shape as values: under a
    list's key, the names of the items to take away from that list; under an object's key, what
    to take away inside that object. check_given has already made sure each one is in given.

    Only as many copies of a name go as the file's own ancestors gave, counted in given, and from
    the end, where they come in the merge, so a copy a sibling parent gave stays.

    Arguments:
        values: everything merged so far on the line.
        remove: the file's `remove`, or the part of it for this object.
        given: the merge of the file's own ancestors.
    """
    result = dict(values)
    for key, names in remove.items():
        current = result[key]
        if isinstance(names, dict):
            result[key] = take_away(as_object(current, key), names, as_object(given[key], key))
        else:
            kept = as_list(current, key)
            for name in as_names(names, key):
                count = sum(1 for item in as_list(given[key], key) if is_named(item, name))
                kept = without_last(kept, name, count)
            result[key] = kept
    return result


def parents_of(values: JsonObject, field: str) -> list[str]:
    """The `inherits` list of a file or object, once it's sure it is a list of paths."""
    parents = values.get(INHERITS, [])
    if not isinstance(parents, list) or not all(isinstance(each, str) for each in parents):
        raise DataFileError(f"{field}/{INHERITS}: give a list of paths")
    return as_names(parents, f"{field}/{INHERITS}")


def removal_of(values: JsonObject, field: str) -> JsonObject:
    """The `remove` of a file or object, once it's sure it is an object."""
    remove = values.get(REMOVE, {})
    if not isinstance(remove, dict):
        raise DataFileError(f"{field}/{REMOVE}: give an object, shaped like the values")
    return remove


def own_values(values: JsonObject) -> JsonObject:
    """A file's or object's values without the keys that belong to it alone."""
    return {key: value for key, value in values.items() if key not in OWN_KEYS}


@dataclasses.dataclass(frozen=True, slots=True)
class Loader:
    """Reads data files and schema files from one folder, merging in what each inherits.

    Fields:
        root: the folder that every file's path, and every path in `inherits` and `$ref`, is
            counted from. For the program it's the repo's top folder, so a campaign's file can
            inherit "base/datafiles/mixins/creature.json"; a test reads from its own folder.
        read_before: each file read so far, by its path, so it's read from disk once. The
            Loader is frozen, so the dict can't be replaced, only filled.
    """

    root: pathlib.Path
    read_before: dict[str, JsonObject] = dataclasses.field(default_factory=dict)

    def read(self, name: str) -> JsonObject:
        """The file at name, as it is on disk, with nothing merged in. Each file is read from disk
        once per Loader, which lasts for one load, and every later read gets a copy of it, so no
        caller can change what the next one reads."""
        if name not in self.read_before:
            try:
                with open(self.root / name, encoding="utf-8") as handle:
                    values: JsonValue = json.load(handle)
            except (OSError, json.JSONDecodeError) as error:
                raise DataFileError(f"{name}: {error}") from error
            if not isinstance(values, dict):
                raise DataFileError(f"{name}: a data file holds one object")
            self.read_before[name] = values
        return copy.deepcopy(self.read_before[name])

    def is_abstract(self, name: str) -> bool:
        """True if the file at name says it's abstract. Its children don't inherit that."""
        return self.read(name).get(ABSTRACT, False) is True

    def ancestors(self, parents: list[str], inheriting: tuple[str, ...]) -> list[str]:
        """Every file that a file or object with these parents inherits from, in the order they're
        merged: each parent's own ancestors before it, and each file once, the first time it comes
        up, so a file that two parents share gives its lists once, not twice.

        Arguments:
            parents: the `inherits` list of the file or object.
            inheriting: the files on the way down, for the message if a file inherits from itself.
        """
        found: list[str] = []
        for parent in parents:
            if parent in inheriting:
                raise DataFileError(f"{parent}: inherits from itself through {list(inheriting)}")
            grandparents = parents_of(self.read(parent), parent)
            for ancestor in [*self.ancestors(grandparents, (*inheriting, parent)), parent]:
                if ancestor not in found:
                    found.append(ancestor)
        return found

    def merge_line(self, line: list[str]) -> JsonObject:
        """The files on line merged in order, each taking away what its `remove` names before
        merging its own values over everything so far."""
        merged: JsonObject = {}
        for each in line:
            merged = self.merge_in(merged, self.read(each), each)
        return merged

    def merge_in(self, merged: JsonObject, values: JsonObject, field: str) -> JsonObject:
        """merged with one more file or object merged in: what its `remove` names taken away,
        once it's sure its own ancestors gave it, then its own values merged over the rest.

        Arguments:
            merged: everything merged so far on the line.
            values: the file or object, as it's written.
            field: where it is, for the messages.
        """
        remove = removal_of(values, field)
        if remove:
            given = self.merge_line(self.ancestors(parents_of(values, field), ()))
            check_given(given, remove, field)
            merged = take_away(merged, remove, given)
        result = as_object(merge(merged, own_values(values), field), field)
        return result

    def load(self, name: str) -> JsonObject:
        """The file at name with what it inherits merged in, and the objects inside it that
        inherit merged too. Each of those keeps its `inherits`, which says what class it's an
        object of; the file's own `inherits`, `remove` and `abstract` are gone."""
        values = self.read(name)
        line = self.ancestors(parents_of(values, name), (name,))
        merged = self.merge_in(self.merge_line(line), values, name)
        resolved = as_object(self.resolve(merged, name), name)
        return resolved

    def resolve(self, value: JsonValue, field: str) -> JsonValue:
        """value with every object inside it that inherits merged with its ancestors."""
        result: JsonValue
        if isinstance(value, dict) and INHERITS in value:
            line = self.ancestors(parents_of(value, field), ())
            merged = self.merge_in(self.merge_line(line), value, field)
            result = {INHERITS: value[INHERITS], **as_object(self.resolve(merged, field), field)}
        elif isinstance(value, dict):
            result = {key: self.resolve(item, f"{field}/{key}") for key, item in value.items()}
        elif isinstance(value, list):
            result = [self.resolve(item, f"{field}/{index}") for index, item in enumerate(value)]
        else:
            result = value
        return result


def checked_part(value: JsonValue) -> JsonValue:
    """value as the schemas see it: without the loader's own keys in any object inside it."""
    result: JsonValue
    if isinstance(value, dict):
        result = {
            key: checked_part(item) for key, item in value.items() if key not in LOADER_KEYS
        }
    elif isinstance(value, list):
        result = [checked_part(item) for item in value]
    else:
        result = value
    return result


def inheriting_objects(value: JsonValue, field: str) -> list[tuple[str, JsonObject]]:
    """Every object inside value that inherits, with where it is, outermost first."""
    found: list[tuple[str, JsonObject]] = []
    if isinstance(value, dict):
        if INHERITS in value:
            found.append((field, value))
        for key, item in value.items():
            found.extend(inheriting_objects(item, f"{field}/{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(inheriting_objects(item, f"{field}/{index}"))
    return found


def references_in(value: JsonValue) -> list[str]:
    """The path in every `$ref` inside a schema."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref" and isinstance(item, str):
                found.append(item)
            else:
                found.extend(references_in(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(references_in(item))
    return found


def with_scheme(value: JsonValue) -> JsonValue:
    """A schema with SCHEME in front of every `$ref` path in it."""
    result: JsonValue
    if isinstance(value, dict):
        result = {
            key: f"{SCHEME}{item}" if key == "$ref" else with_scheme(item)
            for key, item in value.items()
        }
    elif isinstance(value, list):
        result = [with_scheme(item) for item in value]
    else:
        result = value
    return result


def all_of(paths: list[str]) -> JsonObject:
    """A schema that an object meets when it meets every schema at paths."""
    return {"allOf": [{"$ref": path} for path in paths]}


@dataclasses.dataclass(frozen=True, slots=True)
class Checker:
    """Checks merged data files against the schemas their ancestors name.

    Fields:
        loader: reads and merges the files.
    """

    loader: Loader

    def schema_of(self, name: str) -> JsonObject:
        """The schema at name: a schema file as written, or, for a data file, every schema it
        and its ancestors name in `schema`, all of which an object of its class must meet."""
        schema: JsonObject
        if is_schema_file(name):
            schema = self.loader.read(name)
        else:
            schema = all_of(schemas_of(self.loader.load(name), name))
        return schema

    def registry(self, names: list[str]) -> referencing.Registry[referencing.jsonschema.Schema]:
        """Every schema that names reach through `$ref`s, each found by its path from the repo's
        top folder. Every `$ref` is given a scheme of its own, so the path in it is counted from
        the top folder, as the files write it, not from the folder of the schema it's in.

        Arguments:
            names: the schema files and data files a merged file's `schema` names.
        """
        resources = []
        waiting = list(names)
        seen: set[str] = set()
        while waiting:
            name = waiting.pop()
            if name not in seen:
                seen.add(name)
                schema = self.schema_of(name)
                waiting.extend(references_in(schema))
                resource = referencing.jsonschema.DRAFT202012.create_resource(with_scheme(schema))
                resources.append((f"{SCHEME}{name}", resource))
        registry: referencing.Registry[referencing.jsonschema.Schema] = (
            referencing.Registry().with_resources(resources)
        )
        return registry

    def problems(self, values: JsonObject, field: str, required: bool) -> list[str]:
        """What's wrong with values against the schemas named in their `schema`, each naming the
        field.

        Arguments:
            values: a merged file or object, with its `schema` list.
            field: where values are, for the messages.
            required: False for an abstract file, which is checked only for the values it gives,
                leaving its required fields to the files that inherit it.
        """
        names = schemas_of(values, field)
        schema = as_object(with_scheme(all_of(names)), field)
        validator = jsonschema.Draft202012Validator(schema, registry=self.registry(names))
        found = [
            f"{field}/{'/'.join(str(part) for part in error.absolute_path)}: {error.message}"
            for error in validator.iter_errors(checked_part(values))
            if required or error.validator != "required"
        ]
        found.extend(self.unknown_fields(values, field))
        return found

    def field_names(self, schema: JsonObject, name: str) -> set[str]:
        """Every field a schema lists in its `properties`, and in those of the schemas its `allOf`
        takes in, inline or by `$ref` to another schema file.

        Arguments:
            schema: the schema, or a part of one inside `allOf`.
            name: the schema file it's in, for the messages.
        """
        found = set(as_object(schema.get("properties", {}), name))
        for part in as_list(schema.get("allOf", []), f"{name}/allOf"):
            inner = as_object(part, f"{name}/allOf")
            reference = inner.get("$ref")
            if isinstance(reference, str):
                found.update(self.field_names(self.loader.read(reference), reference))
            else:
                found.update(self.field_names(inner, name))
        return found

    def unknown_fields(self, values: JsonObject, field: str) -> list[str]:
        """A problem for each field of values that none of the schemas named in their `schema`
        lists in its `properties`, so a misspelled or stray field is an error. Each schema file
        can't forbid other fields itself, since a data file meets several at once and each would
        forbid the others' fields.

        Arguments:
            values: a merged file or object, with its `schema` list.
            field: where values are, for the messages.
        """
        allowed: set[str] = set()
        for name in schemas_of(values, field):
            allowed.update(self.field_names(self.loader.read(name), name))
        return [
            f"{field}/{key}: no schema it names lists this field"
            for key in as_object(checked_part(values), field)
            if key not in allowed
        ]

    def check(self, name: str) -> JsonObject:
        """The file at name, merged, once it and every object inside it that inherits meet their
        schemas. Raises DataFileError listing every problem, not just the first."""
        values = self.loader.load(name)
        required = not self.loader.is_abstract(name)
        found = self.problems(values, name, required)
        for field, inner in inheriting_objects(values, name):
            found.extend(self.problems(inner, field, required))
        if found:
            # An object in a stack is checked twice, by the outer file's schema through its
            # `$ref` and by its own ancestors' schemas, so the same problem can come up twice.
            raise DataFileError("\n".join(dict.fromkeys(found)))
        return values


def frozen(value: object) -> object:
    """value with every list in it made a tuple and every dict a frozendict, at every depth."""
    result: object
    if isinstance(value, list):
        result = tuple(frozen(item) for item in value)
    elif isinstance(value, dict):
        result = frozendict({key: frozen(item) for key, item in value.items()})
    else:
        result = value
    return result


def freeze_fields(made: _typeshed.DataclassInstance) -> None:
    """Make every list and dict in made's fields a tuple or frozendict. Each generated class
    calls it after `__init__`, so an object made with its class's defaults, which the tool writes
    as lists and dicts, can't be changed either. made is frozen, so this goes around its
    `__setattr__`, once, while it's being made."""
    for each in dataclasses.fields(made):
        object.__setattr__(made, each.name, frozen(getattr(made, each.name)))


def class_of(name: str) -> type:
    """The class generated for the data file at name."""
    module_name = ".".join([GENERATED_PACKAGE, *pathlib.PurePosixPath(name).with_suffix("").parts])
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as error:
        raise DataFileError(f"{name}: no class built for it; build the classes first") from error
    kind: type = getattr(module, class_name(name))
    return kind


def build(checker: Checker, name: str) -> object:
    """An object of the class generated for the data file at name, made from its checked, merged
    values. Each object inside it that inherits becomes an object of its parent's class."""
    return make(class_of(name), checker.check(name), name)


def make(kind: type, values: JsonObject, field: str) -> object:
    """An object of kind, a generated class, made from merged values.

    Arguments:
        kind: the class to make.
        values: its merged values, each converted by its field's type.
        field: where the values are, for the messages.
    """
    hints = typing.get_type_hints(kind)
    unknown = [key for key in values if key not in hints and key not in LOADER_KEYS]
    if unknown:
        raise DataFileError(f"{field}: {kind.__name__} has no field {unknown}")
    arguments = {
        key: convert(hints[key], value, f"{field}/{key}")
        for key, value in values.items()
        if key not in LOADER_KEYS
    }
    try:
        made: object = kind(**arguments)
    except TypeError as error:
        raise DataFileError(f"{field}: {error}") from error
    return made


def is_built(hint: object) -> bool:
    """True for a type that convert builds something for: a generated class, a list or a map.
    A plain value, such as a string out of a list of names, passes through as it is."""
    origin = typing.get_origin(hint)
    return (isinstance(hint, type) and dataclasses.is_dataclass(hint)) or origin in (
        collections.abc.Sequence,
        collections.abc.Mapping,
    )


def convert(hint: object, value: JsonValue, field: str) -> object:
    """value as the type hint says: an object of a generated class, a tuple for a list and a
    frozendict for an object, so nothing made from a data file can change.

    Arguments:
        hint: the field's type, as the generated class gives it.
        value: the merged value.
        field: where it is, for the messages.
    """
    origin = typing.get_origin(hint)
    arguments = typing.get_args(hint)
    result: object
    if origin is types.UnionType:
        kinds = [each for each in arguments if each is not types.NoneType]
        if len(kinds) > 1 and any(is_built(each) for each in kinds):
            raise DataFileError(f"{field}: can't tell which of {hint} to make")
        result = None if value is None else convert(kinds[0], value, field)
    elif isinstance(value, dict) and INHERITS in value:
        result = make_inheriting(hint, value, field)
    elif isinstance(hint, type) and dataclasses.is_dataclass(hint):
        result = make(hint, as_object(value, field), field)
    elif origin is collections.abc.Sequence:
        result = tuple(
            convert(arguments[0], item, f"{field}/{index}")
            for index, item in enumerate(as_list(value, field))
        )
    elif origin is collections.abc.Mapping:
        result = frozendict(
            {
                key: convert(arguments[1], item, f"{field}/{key}")
                for key, item in as_object(value, field).items()
            }
        )
    else:
        result = value
    return result


def make_inheriting(hint: object, value: JsonObject, field: str) -> object:
    """An object of the class of the one file it inherits, which must be the field's class or
    one of its subclasses, so a Sorcerer level fits where a Level is asked for."""
    parents = parents_of(value, field)
    if len(parents) != 1:
        raise DataFileError(f"{field}: an object inheriting several files isn't supported yet")
    kind = class_of(parents[0])
    if inspect.isabstract(kind):
        raise DataFileError(
            f"{field}: {parents[0]} is abstract, so nothing can be made of it alone; inherit a "
            "file that inherits it, such as base/datafiles/default_monsters/goblin.json"
        )
    if not (isinstance(hint, type) and issubclass(kind, hint)):
        raise DataFileError(f"{field}: {kind.__name__} isn't a {hint}")
    return make(kind, value, field)
