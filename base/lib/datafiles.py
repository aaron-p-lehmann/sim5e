"""Data files and schema files: reading one, with everything it inherits merged in
(base/docs/design/data_files.md, section 3), checking it against its schema, and turning it into
the dataclass built from that schema (section 2).

A file names the files it inherits from in an `inherits` list, each by its path from the folder
the loader reads from. The loader merges those files in the list's order, each over the ones
before it, takes away what the file's `remove` says, then merges the file itself over all of them.
A data file names its schema in `schema`, which it can inherit like any plain value."""

import dataclasses
import json
import pathlib
import typing

import dacite
import jsonschema
import referencing
import referencing.jsonschema

type JsonValue = typing.Any
type JsonObject = dict[str, JsonValue]

# The keys the loader reads itself, which no schema describes. Only `schema` is inherited.
INHERITS = "inherits"
REMOVE = "remove"
SCHEMA = "schema"


class DataFileError(Exception):
    """A data file or schema file that can't be read, merged or checked. The message names the
    file and, where there is one, the field."""


def merge(earlier: JsonValue, later: JsonValue, field: str) -> JsonValue:
    """Two values merged, later over earlier, by the rules in data_files.md, section 3: two objects
    key by key, two lists joined in order, anything else the later value.

    Arguments:
        earlier: the value so far, from the files merged before.
        later: the value from the next file, which wins where they differ.
        field: where the values are, such as "weapons/0/damage", for the message if an object
            meets a list, which no rule merges.
    """
    result: JsonValue
    if isinstance(earlier, dict) and isinstance(later, dict):
        result = dict(earlier)
        for key, value in later.items():
            if key in result:
                result[key] = merge(result[key], value, f"{field}/{key}")
            else:
                result[key] = value
    elif isinstance(earlier, list) and isinstance(later, list):
        result = earlier + later
    elif isinstance(earlier, (dict, list)) or isinstance(later, (dict, list)):
        raise DataFileError(f"{field}: an object or a list can only be merged with its own kind")
    else:
        result = later
    return result


def is_named(item: JsonValue, name: str) -> bool:
    """True if a list item is this name, or an object whose `name` is this name."""
    return item == name or (isinstance(item, dict) and item.get("name") == name)


def take_away(values: JsonObject, remove: JsonObject, field: str) -> JsonObject:
    """values with what remove names taken away (data_files.md, section 3, rule 4). remove has the
    same shape as values: under a list's key, the names of the items to take away from that list;
    under an object's key, what to take away inside that object.

    Arguments:
        values: what the parents gave, merged.
        remove: the file's `remove`, or the part of it for this object.
        field: where values is, for the message if remove names something that isn't there.
    """
    result = dict(values)
    for key, names in remove.items():
        try:
            current = result[key]
        except KeyError as error:
            raise DataFileError(f"{field}/{key}: removed, but nothing gave it") from error
        if isinstance(names, dict) and isinstance(current, dict):
            result[key] = take_away(current, names, f"{field}/{key}")
        elif isinstance(names, list) and isinstance(current, list):
            missing = [name for name in names if not any(is_named(item, name) for item in current)]
            if missing:
                raise DataFileError(f"{field}/{key}: removed, but nothing gave {missing}")
            result[key] = [
                item for item in current if not any(is_named(item, name) for name in names)
            ]
        else:
            raise DataFileError(
                f"{field}/{key}: remove a list's items by name, or inside an object"
            )
    return result


@dataclasses.dataclass(frozen=True, slots=True)
class Loader:
    """Reads data files and schema files from one folder, merging in what each inherits.

    Fields:
        root: the folder that every file's path, and every path in `inherits`, is counted from.
            For the program it's the repo's top folder, so a campaign's file can inherit
            "base/datafiles/units/unit.json"; a test reads from its own folder.
    """

    root: pathlib.Path

    def read(self, name: str) -> JsonObject:
        """The file at name, as it is on disk, with nothing merged in."""
        path = self.root / name
        try:
            with open(path, encoding="utf-8") as handle:
                values = json.load(handle)
        except (OSError, json.JSONDecodeError) as error:
            raise DataFileError(f"{name}: {error}") from error
        if not isinstance(values, dict):
            raise DataFileError(f"{name}: a data file holds one object")
        return values

    def ancestors(self, name: str, inheriting: tuple[str, ...]) -> list[str]:
        """Every file that name inherits from, in the order they're merged: each parent's own
        ancestors before it, and each file once, the first time it comes up, so a file that two
        parents share (a goblin that is also undead, both starting from the unit file) gives its
        lists once, not twice.

        Arguments:
            name: the file whose ancestors are wanted.
            inheriting: the files on the way down to name, for the message if a file inherits from
                itself.
        """
        if name in inheriting:
            raise DataFileError(f"{name}: inherits from itself through {list(inheriting)}")
        found: list[str] = []
        for parent in self.read(name).get(INHERITS, []):
            for ancestor in [*self.ancestors(parent, (*inheriting, name)), parent]:
                if ancestor not in found:
                    found.append(ancestor)
        return found

    def load(self, name: str) -> JsonObject:
        """The file at name with what it inherits merged in, and without the `inherits` and
        `remove` keys, which belong to one file. Each file in the merge order (its ancestors, then
        the file itself) first takes away what its `remove` names from everything merged so far,
        then merges its own values over it."""
        merged: JsonObject = {}
        for each in [*self.ancestors(name, ()), name]:
            values = self.read(each)
            merged = take_away(merged, values.get(REMOVE, {}), each)
            own = {key: value for key, value in values.items() if key not in (INHERITS, REMOVE)}
            merged = merge(merged, own, each)
        return merged


def schema_names(loader: Loader, folder: str) -> list[str]:
    """The names of the schemas in folder, each its file's name without `.json`, in name order."""
    return sorted(path.stem for path in (loader.root / folder).glob("*.json"))


def merged_schemas(loader: Loader, folder: str) -> dict[str, JsonObject]:
    """Every schema in folder, by name, each with what it inherits merged in."""
    return {name: loader.load(f"{folder}/{name}.json") for name in schema_names(loader, folder)}


def schema_registry(schemas: dict[str, JsonObject]) -> referencing.Registry[JsonValue]:
    """The schemas by their `$id`, so a `$ref` in one finds another."""
    resources = [
        (schema["$id"], referencing.jsonschema.DRAFT202012.create_resource(schema))
        for schema in schemas.values()
    ]
    registry: referencing.Registry[JsonValue] = referencing.Registry().with_resources(resources)
    return registry


@dataclasses.dataclass(frozen=True, slots=True)
class DataFiles:
    """Reads data files, checks each against its schema and turns it into the dataclass built
    from that schema.

    Fields:
        loader: reads the data files and merges what they inherit.
        schemas: the merged schemas, by name, that the files name in `schema`.
    """

    loader: Loader
    schemas: dict[str, JsonObject]

    def check(self, name: str) -> tuple[str, JsonObject]:
        """The file at name, merged, and the name of its schema, once its values pass that
        schema. Raises DataFileError naming the file and each field that fails."""
        values = self.loader.load(name)
        schema_name = values.pop(SCHEMA, "")
        try:
            schema = self.schemas[schema_name]
        except KeyError as error:
            raise DataFileError(f"{name}: no schema called {schema_name!r}") from error
        validator = jsonschema.Draft202012Validator(
            schema, registry=schema_registry(self.schemas)
        )
        problems = [
            f"{name}: {'/'.join(str(part) for part in error.absolute_path) or '(the file)'}: "
            f"{error.message}"
            for error in validator.iter_errors(values)
        ]
        if problems:
            raise DataFileError("\n".join(problems))
        return schema_name, values

    def load_as[Kind](self, name: str, kind: type[Kind]) -> Kind:
        """The file at name as kind, a dataclass built from a schema. The file must name kind's
        schema, the module kind comes from (generated.base.unit.Unit is the unit schema's).

        Arguments:
            name: the file's path from the loader's folder.
            kind: what the caller needs the file to be, so a weapon file can't be read as a unit.
        """
        schema_name, values = self.check(name)
        wanted = kind.__module__.rsplit(".", 1)[-1]
        if schema_name != wanted:
            raise DataFileError(f"{name}: names the {schema_name} schema, not {wanted}")
        return dacite.from_dict(kind, values, dacite.Config(strict=True))
