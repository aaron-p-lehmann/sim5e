"""Build the classes generated from the data files (base/docs/design/data_files.md, section 2),
or take them away, for tox: its clean env takes them away, and its tests and lint envs build them
first, so the tests and mypy use classes from the data files as they are now. The program builds
them the same way, as a step of its own before it runs, and checks at start that they're up to
date (base/lib/generated.py).

Every data file becomes its own frozen dataclass, made by datamodel-code-generator. For each data
file this writes a schema for the tool, whose `allOf` names its parents' schemas, so the tool
makes the parents' classes its bases; whose fields are the ones from the schema files the file
names; and whose defaults are the file's merged values. The tool writes each class in a module of
its own, and each folder's package brings in its data files' classes, so a class is named by its
folder: base/datafiles/controllers/creature_controller.json's is
generated.base.datafiles.controllers.CreatureController. Each build empties the folder first, so
nothing runs against old classes, and writes down what it was built from.

    python3 -m tools.generated clean   take the built classes away
    python3 -m tools.generated build   empty the folder, then build them
"""

import collections
import json
import os
import pathlib
import shutil
import sys
import tempfile

import datamodel_code_generator

import base.lib.datafiles.checker
import base.lib.datafiles.loader
import base.lib.datafiles.values
import base.lib.generated

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject

# Our copy of datamodel-code-generator's dataclass template, with abstract classes added.
TEMPLATES = pathlib.Path(__file__).parent / "templates"


def empty(root: pathlib.Path) -> None:
    """Take away every class built before, so a build never sees old ones. There may be none."""
    try:
        shutil.rmtree(root / base.lib.generated.PACKAGE)
    except FileNotFoundError:
        pass


def reference(target: str, written_at: str) -> str:
    """The `$ref` to target, a path from the repo's top folder, as it's written in the schema for
    the tool at written_at, since the tool reads a `$ref` from the folder of the schema it's in.

    Arguments:
        target: the file the `$ref` points at.
        written_at: where the schema holding the `$ref` goes, also a path from the top folder.
    """
    folder = pathlib.PurePosixPath(written_at).parent.as_posix()
    return os.path.relpath(target, folder)


def with_references(
    value: JsonValue, source: str, written_at: str, found: set[str]
) -> JsonValue:
    """value with every `$ref` in it rewritten for the schema at written_at, and each schema file
    it names added to found, so that file is written out for the tool too. A `$ref` to a data
    file isn't added, since every data file's schema is written anyway. A `$ref` that points
    inside a file, after a `#`, keeps that part, and one that starts with `#`, pointing inside
    the schema it's in, is pointed at source, since value may be copied somewhere else.

    Arguments:
        value: part of a schema, whose `$ref`s are paths from the top folder.
        source: the schema file value comes from.
        written_at: where the schema holding it goes.
        found: the schema files named so far.
    """
    result: JsonValue
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "$ref" and isinstance(item, str):
                named = base.lib.datafiles.values.file_of(item)
                target = named or source
                if base.lib.datafiles.values.is_schema_file(target):
                    found.add(target)
                result[key] = reference(target, written_at) + item[len(named):]
            else:
                result[key] = with_references(item, source, written_at, found)
    elif isinstance(value, list):
        result = [with_references(item, source, written_at, found) for item in value]
    else:
        result = value
    return result


def holds_inheriting(value: JsonValue) -> bool:
    """True if value is, or holds at any depth, an object that inherits, like a stack's entry."""
    result: bool
    if isinstance(value, dict):
        result = base.lib.datafiles.values.INHERITS in value or any(
            holds_inheriting(item) for item in value.values()
        )
    elif isinstance(value, list):
        result = any(holds_inheriting(item) for item in value)
    else:
        result = False
    return result


def field_schema(
    schema_name: str, key: str, value: JsonValue, name: str, found: set[str]
) -> JsonObject:
    """The schema of one field, for the schema of a data file's class. A field that is an object
    with fields of its own is a `$ref` into its schema file, so it's one class wherever the field
    is written again; any other field is copied, so its type reads plainly in the class.

    Arguments:
        schema_name: the schema file that lists the field.
        key: the field.
        value: the field's schema, as that file gives it.
        name: the data file whose class's schema this goes in, which its `$ref`s count from.
        found: the schema files named so far, which the field's `$ref`s add to.
    """
    field = base.lib.datafiles.values.as_object(value, f"{schema_name}/{key}")
    result: JsonObject
    if "properties" in field:
        found.add(schema_name)
        result = {"$ref": f"{reference(schema_name, name)}#/properties/{key}"}
    else:
        result = base.lib.datafiles.values.as_object(
            with_references(field, schema_name, name, found), f"{schema_name}/{key}"
        )
    return result


def class_fields(
    loader: base.lib.datafiles.loader.Loader, name: str, merged: JsonObject, found: set[str]
) -> tuple[JsonObject, list[JsonValue]]:
    """The fields of the data file at name's class, and which of them are required: each field
    of the schema files the file itself names, and every field the file gives a value for, with
    that merged value as the field's default. An inherited field is written again in each file
    that gives it a value, so that file's class has its own default.

    A field whose value holds an object that inherits, like a species stack, gets no default, so
    it must be given when an object is made: the tool would make each entry of the field's
    declared class rather than its own, so base/lib/datafiles/objects.py makes those.

    Arguments:
        loader: reads the schema files.
        name: the data file.
        merged: the data file, merged.
        found: the schema files named so far, which the fields' `$ref`s add to.
    """
    own_schemas = base.lib.datafiles.checker.schemas_of(loader.read(name), name)
    properties: JsonObject = {}
    required: list[JsonValue] = []
    for schema_name in dict.fromkeys(base.lib.datafiles.checker.schemas_of(merged, name)):
        schema_file = loader.read(schema_name)
        wanted = base.lib.datafiles.values.as_names(
            schema_file.get("required", []), f"{schema_name}/required"
        )
        fields = base.lib.datafiles.values.as_object(
            schema_file.get("properties", {}), f"{schema_name}/properties"
        )
        for key, value in fields.items():
            if schema_name in own_schemas or key in merged:
                field = field_schema(schema_name, key, value, name, found)
                if key in merged and not holds_inheriting(merged[key]):
                    field["default"] = base.lib.datafiles.values.without_loader_keys(merged[key])
                if key in merged or key in wanted:
                    required.append(key)
                properties[key] = field
    return properties, required


def class_schema(
    loader: base.lib.datafiles.loader.Loader, name: str, found: set[str]
) -> JsonObject:
    """The schema the tool makes the data file at name's class from: a title naming the class,
    its parents in `allOf`, and its fields (see class_fields).

    Arguments:
        loader: reads and merges the files.
        name: the data file.
        found: the schema files named so far, which the fields' `$ref`s add to.
    """
    properties, required = class_fields(loader, name, loader.load(name), found)
    schema: JsonObject = {
        "title": base.lib.datafiles.values.class_name(name),
        "type": "object",
    }
    parents = base.lib.datafiles.loader.parents_of(loader.read(name), name)
    if parents:
        schema["allOf"] = [{"$ref": reference(parent, name)} for parent in parents]
    if properties:
        schema["properties"] = properties
        schema["required"] = required
    return schema


def write_json(path: pathlib.Path, values: JsonValue) -> None:
    """values written as JSON at path, making its folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values), encoding="utf-8")


def write_schemas(
    root: pathlib.Path, folders: tuple[str, ...], into: pathlib.Path
) -> dict[str, dict[str, bool]]:
    """Write a schema for the class of each data file in folders, and each schema file their
    fields name, into the folder into, at the same paths as in the repo. Returns the tool's extra
    template data, which marks the abstract files' classes.

    Arguments:
        root: the repo's top folder, which the files' paths are counted from.
        folders: the folders whose data files become classes.
        into: where the schemas for the tool go.
    """
    loader = base.lib.datafiles.loader.Loader(root)
    found: set[str] = set()
    abstract: dict[str, dict[str, bool]] = {}
    for name in base.lib.generated.data_file_names(root, folders):
        write_json(into / name, class_schema(loader, name, found))
        if loader.is_abstract(name):
            # The tool looks a class's extra data up by its schema's path first, which belongs
            # to one file, where two files' classes can share a name.
            abstract[f"{name}#"] = {"abstract": True}
    written: set[str] = set()
    while found - written:
        schema_name = sorted(found - written)[0]
        written.add(schema_name)
        schema = with_references(loader.read(schema_name), schema_name, schema_name, found)
        write_json(into / schema_name, schema)
    return abstract


def folder_packages(names: list[str]) -> dict[str, str]:
    """What each folder's `__init__.py` holds, by the folder's path from the top folder: it brings
    in the class of each data file in that folder, not in the folders inside it, and names them in
    `__all__`, so mypy counts them as the package's own.

    Arguments:
        names: the data files, by their paths from the top folder.
    """
    classes: dict[str, list[tuple[str, str]]] = {}
    for name in names:
        path = pathlib.PurePosixPath(name)
        module_and_class = (path.stem, base.lib.datafiles.values.class_name(name))
        classes.setdefault(path.parent.as_posix(), []).append(module_and_class)
    result: dict[str, str] = {}
    for folder, found in classes.items():
        lines = ['"""The classes of the data files in this folder."""', ""]
        lines.extend(f"from .{module} import {kind}" for module, kind in found)
        lines.extend(["", "__all__ = ["])
        lines.extend(f'    "{kind}",' for _, kind in found)
        lines.append("]")
        result[folder] = "\n".join(lines) + "\n"
    return result


def build(
    root: pathlib.Path, folders: tuple[str, ...] = base.lib.generated.DATA_FOLDERS
) -> None:
    """Empty the folder, then build a frozen dataclass for each data file in folders, and write
    down what they were built from.

    Arguments:
        root: the repo's top folder, which the files' paths and the folder are counted from.
        folders: the folders whose data files become classes.
    """
    empty(root)
    output = root / base.lib.generated.PACKAGE
    with tempfile.TemporaryDirectory() as schema_folder:
        abstract = write_schemas(root, folders, pathlib.Path(schema_folder))
        datamodel_code_generator.generate(
            pathlib.Path(schema_folder),
            input_file_type=datamodel_code_generator.InputFileType.JsonSchema,
            output=output,
            output_model_type=datamodel_code_generator.DataModelType.DataclassesDataclass,
            frozen_dataclasses=True,
            keyword_only=True,
            custom_template_dir=TEMPLATES,
            extra_template_data=collections.defaultdict(dict, abstract),
            additional_imports=[
                "abc.ABC",
                "abc.abstractmethod",
                "base.lib.datafiles.objects.freeze_fields",
            ],
            apply_default_values_for_required_fields=True,
            keep_defaults_of_inherited_required_fields=True,
            allof_class_hierarchy=datamodel_code_generator.AllOfClassHierarchy.Always,
            allof_merge_mode=datamodel_code_generator.AllOfMergeMode.NoMerge,
            deserialize_default_values=[datamodel_code_generator.DefaultValueType.Model],
            target_python_version=datamodel_code_generator.PythonVersion.PY_315,
            use_standard_collections=True,
            use_generic_container_types=True,
            use_union_operator=True,
            use_title_as_name=True,
            enum_field_as_literal=datamodel_code_generator.LiteralType.All,
            disable_timestamp=True,
            formatters=[datamodel_code_generator.Formatter.BUILTIN],
        )
    (output / "__init__.py").touch()
    names = base.lib.generated.data_file_names(root, folders)
    for folder, text in folder_packages(names).items():
        (output / folder / "__init__.py").write_text(text, encoding="utf-8")
    (root / base.lib.generated.BUILT_FROM).write_text(
        base.lib.generated.fingerprint(
            root, folders, base.lib.generated.build_file_names(root)
        ),
        encoding="utf-8",
    )


def main(arguments: list[str]) -> int:
    """Do what the one argument says. Returns the exit code."""
    root = pathlib.Path(".")
    match arguments:
        case ["clean"]:
            empty(root)
            status = 0
        case ["build"]:
            build(root)
            status = 0
        case _:
            print(__doc__)
            status = 2
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
