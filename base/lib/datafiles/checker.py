"""Checking a merged data file against the schemas its ancestors name
(base/docs/design/data_files.md, section 2).

An abstract file names, in `schema`, the schema files for the fields it adds. `schema` is a list,
so it joins down the line like any other, and a file must meet every schema in its merged list.
The schema files are plain JSON Schema, with each `$ref` a path from the repo's top folder: one to
a schema file pulls in that schema, and one to a data file means an object of that file's class,
which must meet the schemas that file names. Every problem is reported, not just the first, each
naming its file and field, and a field that none of the named schemas lists is a problem too.
"""

import dataclasses

import jsonschema
import referencing
import referencing.jsonschema

import base.lib.datafiles.loader
import base.lib.datafiles.values

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject
type Registry = referencing.Registry[referencing.jsonschema.Schema]

# Put in front of each `$ref` path when checking, so JSON Schema finds each schema by its path
# from the repo's top folder, as the files write it, and not from the folder of the schema the
# `$ref` is in.
SCHEME = "sim5e:"


def schemas_of(values: JsonObject, field: str) -> list[str]:
    """The schema files a merged file or object names in `schema`."""
    key = base.lib.datafiles.values.SCHEMA
    return base.lib.datafiles.values.as_names(values.get(key, []), f"{field}/{key}")


def all_of(names: list[str]) -> JsonObject:
    """A schema that an object meets when it meets every schema at names, each a path from the
    repo's top folder."""
    return {"allOf": [{"$ref": name} for name in names]}


def references_in(value: JsonValue) -> list[str]:
    """The path in every `$ref` inside a schema that points at a file, at any depth. One that
    points inside the schema it's in, like `#/$defs/positive`, names no file, so it's left out."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref" and isinstance(item, str):
                if not base.lib.datafiles.values.is_local_reference(item):
                    found.append(item)
            else:
                found.extend(references_in(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(references_in(item))
    return found


def with_scheme(value: JsonValue) -> JsonValue:
    """A schema with SCHEME in front of every `$ref` path to a file in it, at any depth. One that
    points inside the schema it's in, like `#/$defs/positive`, is left as it is, since JSON
    Schema finds it in the same schema."""
    result: JsonValue
    if isinstance(value, dict):
        result = {
            key: f"{SCHEME}{item}"
            if key == "$ref"
            and isinstance(item, str)
            and not base.lib.datafiles.values.is_local_reference(item)
            else with_scheme(item)
            for key, item in value.items()
        }
    elif isinstance(value, list):
        result = [with_scheme(item) for item in value]
    else:
        result = value
    return result


def inheriting_objects(value: JsonValue, field: str) -> list[tuple[str, JsonObject]]:
    """Every object inside value that inherits, such as each entry in a stack, with where it is,
    outermost first.

    Arguments:
        value: a merged file, or part of one.
        field: where value is, which each object's place is counted from.
    """
    found: list[tuple[str, JsonObject]] = []
    if isinstance(value, dict):
        if base.lib.datafiles.values.INHERITS in value:
            found.append((field, value))
        for key, item in value.items():
            found.extend(inheriting_objects(item, f"{field}/{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(inheriting_objects(item, f"{field}/{index}"))
    return found


@dataclasses.dataclass(frozen=True, slots=True)
class Checker:
    """Checks merged data files against the schemas their ancestors name.

    Fields:
        loader: reads and merges the files, data files and schema files both.
    """

    loader: base.lib.datafiles.loader.Loader

    def schema_of(self, name: str) -> JsonObject:
        """The schema at name, a path from the repo's top folder: a schema file as it's written,
        or, for a data file, one that asks for every schema that file names."""
        schema: JsonObject
        if base.lib.datafiles.values.is_schema_file(name):
            schema = self.loader.read(name)
        else:
            schema = all_of(schemas_of(self.loader.load(name), name))
        return schema

    def registry(self, names: list[str]) -> Registry:
        """Every schema that names reach through `$ref`s, at any depth, each under its path with
        SCHEME in front, so JSON Schema can follow them.

        Arguments:
            names: the schema files and data files to start from, such as a merged file's
                `schema` list.
        """
        resources = []
        waiting = list(names)
        seen: set[str] = set()
        while waiting:
            name = waiting.pop()
            if name not in seen:
                seen.add(name)
                schema = self.schema_of(name)
                waiting.extend(
                    base.lib.datafiles.values.file_of(reference)
                    for reference in references_in(schema)
                )
                resource = referencing.jsonschema.DRAFT202012.create_resource(with_scheme(schema))
                resources.append((f"{SCHEME}{name}", resource))
        registry: Registry = referencing.Registry().with_resources(resources)
        return registry

    def field_names(self, schema: JsonObject, name: str) -> set[str]:
        """Every field a schema lists in its `properties`, and in those of what its `allOf` takes
        in, inline or by `$ref`: to another schema file, to a part of one after `#`, or to a part
        of the same schema file.

        Arguments:
            schema: the schema, or a part of one inside `allOf`.
            name: the schema file it's in, for the messages.
        """
        found = set(base.lib.datafiles.values.as_object(schema.get("properties", {}), name))
        parts = base.lib.datafiles.values.as_list(schema.get("allOf", []), f"{name}/allOf")
        for part in parts:
            inner = base.lib.datafiles.values.as_object(part, f"{name}/allOf")
            reference = inner.get("$ref")
            if isinstance(reference, str):
                target = base.lib.datafiles.values.file_of(reference) or name
                document = self.loader.read(target)
                part_of = base.lib.datafiles.values.pointed_at(document, reference, name)
                found.update(
                    self.field_names(base.lib.datafiles.values.as_object(part_of, name), target)
                )
            else:
                found.update(self.field_names(inner, name))
        return found

    def unknown_fields(self, values: JsonObject, field: str) -> list[str]:
        """A problem for each field of values that none of the schemas they name lists, so a
        misspelled or stray field is an error. A schema file can't forbid other fields itself,
        since a data file meets several at once and each would forbid the others' fields.

        Arguments:
            values: a merged file or object, with its `schema` list.
            field: where values are, for the messages.
        """
        allowed: set[str] = set()
        for name in schemas_of(values, field):
            allowed.update(self.field_names(self.loader.read(name), name))
        given = base.lib.datafiles.values.without_loader_keys(values)
        return [
            f"{field}/{key}: no schema it names lists this field"
            for key in base.lib.datafiles.values.as_object(given, field)
            if key not in allowed
        ]

    def problems(self, values: JsonObject, field: str, required: bool) -> list[str]:
        """What's wrong with values against the schemas they name, each problem naming its field.

        Arguments:
            values: a merged file or object, with its `schema` list.
            field: where values are, for the messages.
            required: False for an abstract file, which is checked only for the values it
                gives, since it leaves some of its required fields to the files that inherit it.
        """
        names = schemas_of(values, field)
        schema = base.lib.datafiles.values.as_object(with_scheme(all_of(names)), field)
        validator = jsonschema.Draft202012Validator(schema, registry=self.registry(names))
        given = base.lib.datafiles.values.without_loader_keys(values)
        found = [
            f"{field}/{'/'.join(str(part) for part in error.absolute_path)}: {error.message}"
            for error in validator.iter_errors(given)
            if required or error.validator != "required"
        ]
        return found + self.unknown_fields(values, field)

    def check(self, name: str) -> JsonObject:
        """The file at name, merged, once it and every object inside it that inherits meet their
        schemas. Raises DataFileError listing every problem, each once."""
        values = self.loader.load(name)
        required = not self.loader.is_abstract(name)
        found = self.problems(values, name, required)
        for field, inner in inheriting_objects(values, name):
            found.extend(self.problems(inner, field, required))
        if found:
            # An entry in a stack is checked twice: by the outer file's schema, through its
            # `$ref` to the stack's mixin, and by its own ancestors' schemas, which include that
            # mixin's. So the same problem can come up twice, and is listed once.
            raise base.lib.datafiles.values.DataFileError("\n".join(dict.fromkeys(found)))
        return values
