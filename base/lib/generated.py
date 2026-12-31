"""The classes generated from the data files (base/docs/design/data_files.md, section 2). Every data
file becomes its own frozen dataclass, made by datamodel-code-generator: for each file, the loader
writes a schema whose `allOf` names its parents' schemas, so the tool makes the parents' classes
its bases, and an abstract file's schema holds the fields from the schema files it names. They're
built into the git-ignored `generated` folder, never checked in: "Checking in generated code is
bad." Each build empties the folder first, and writes down what it was built from, so the program
can check at start that the classes are up to date with the data files."""

import collections
import hashlib
import importlib.metadata
import json
import os
import pathlib
import shutil
import tempfile

import datamodel_code_generator

import base.lib.datafiles

type JsonValue = base.lib.datafiles.JsonValue
type JsonObject = base.lib.datafiles.JsonObject

# Where the classes go, from the repo's top folder, and the file that says what they were built
# from.
FOLDER = base.lib.datafiles.GENERATED_PACKAGE
BUILT_FROM = f"{FOLDER}/built_from.txt"

# The folders whose data files become classes, from the repo's top folder.
DATA_FOLDERS = ("base/datafiles", "echo/datafiles")

# datamodel-code-generator's own dataclass template, with abstract classes added.
TEMPLATES = pathlib.Path(__file__).parent / "templates"


def empty(root: pathlib.Path) -> None:
    """Take away every class built before, so a build or a check never sees old ones."""
    try:
        shutil.rmtree(root / FOLDER)
    except FileNotFoundError:
        pass


def file_names(root: pathlib.Path, folders: tuple[str, ...]) -> list[str]:
    """Every JSON file in folders, data files and schema files, by its path from root, in order."""
    return sorted(
        path.relative_to(root).as_posix()
        for folder in folders
        for path in (root / folder).rglob("*.json")
    )


def data_file_names(root: pathlib.Path, folders: tuple[str, ...]) -> list[str]:
    """The data files in folders, which each become a class, leaving out the schema files."""
    return [
        name for name in file_names(root, folders) if not base.lib.datafiles.is_schema_file(name)
    ]


def fingerprint(root: pathlib.Path, folders: tuple[str, ...]) -> str:
    """A digest of everything the classes are built from: every file in folders, its name and
    what it holds, and the build itself, which is this module's code, the template and the
    generator's version. So a change to any of them makes the classes out of date."""
    digest = hashlib.sha256()
    for name in file_names(root, folders):
        digest.update(name.encode())
        digest.update((root / name).read_bytes())
    digest.update(pathlib.Path(__file__).read_bytes())
    for template in sorted(TEMPLATES.iterdir()):
        digest.update(template.read_bytes())
    digest.update(importlib.metadata.version("datamodel-code-generator").encode())
    return digest.hexdigest()


def is_current(root: pathlib.Path, folders: tuple[str, ...] = DATA_FOLDERS) -> bool:
    """True if the classes were built from the files in folders as they are now."""
    built_from = root / BUILT_FROM
    return built_from.exists() and built_from.read_text(encoding="utf-8") == fingerprint(
        root, folders
    )


def check_current(root: pathlib.Path, folders: tuple[str, ...] = DATA_FOLDERS) -> None:
    """Raise with a clear message unless the classes are up to date, which the program checks
    when it starts, so it never runs against classes from old data files."""
    if not is_current(root, folders):
        raise base.lib.datafiles.DataFileError(
            "the classes are older than the data files: run python3 -m tools.generated build"
        )


def reference(target: str, written_at: str) -> str:
    """The `$ref` to target, a file's path from the top folder, as it's written in the generated
    schema at written_at, which the tool reads relative to its own folder."""
    folder = pathlib.PurePosixPath(written_at).parent.as_posix()
    return os.path.relpath(target, folder)


def with_references(value: JsonValue, written_at: str, found: set[str]) -> JsonValue:
    """value with every `$ref` in it rewritten for the generated schema at written_at, and each
    schema file it names added to found, so that file is written out too.

    Arguments:
        value: part of a schema, whose `$ref`s are paths from the top folder.
        written_at: where the generated schema holding it goes.
        found: the schema files named so far.
    """
    result: JsonValue
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "$ref" and isinstance(item, str):
                if base.lib.datafiles.is_schema_file(item):
                    found.add(item)
                result[key] = reference(item, written_at)
            else:
                result[key] = with_references(item, written_at, found)
    elif isinstance(value, list):
        result = [with_references(item, written_at, found) for item in value]
    else:
        result = value
    return result


def holds_inheriting(value: JsonValue) -> bool:
    """True if value is, or holds, an object that inherits, like a stack's entries."""
    result: bool
    if isinstance(value, dict):
        result = base.lib.datafiles.INHERITS in value or any(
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
    """The schema of the field key, as the schema file schema_name gives it in value, written
    for the class schema of the data file at name. A field that is an object with fields of its
    own is pointed at in its schema file, not copied, so it's one class wherever the field is
    written again; any other is copied, so its type reads plainly in the class.

    Arguments:
        schema_name: the schema file that lists the field.
        key: the field.
        value: the field's schema in that file.
        name: the data file whose class schema it goes in, which its `$ref`s count from.
        found: the schema files named so far, which the field's `$ref`s add to.
    """
    field = base.lib.datafiles.as_object(value, f"{schema_name}/{key}")
    result: JsonObject
    if "properties" in field:
        found.add(schema_name)
        result = {"$ref": f"{reference(schema_name, name)}#/properties/{key}"}
    else:
        result = base.lib.datafiles.as_object(with_references(field, name, found), name)
    return result


def class_schema(
    loader: base.lib.datafiles.Loader, name: str, found: set[str]
) -> JsonObject:
    """The schema the tool makes the class for the data file at name from: its parents in
    `allOf`, the fields of each schema file the file names in its own `schema`, and, as each
    field's default, the file's merged value for it. An inherited field is written again in each
    file that inherits it, so that file's class has its own default.

    A field whose value holds an object that inherits, like a monster's species stack, is
    written again with no default, so it must be given: the tool would make each entry as the
    field's declared class, not as the entry's own, so `base.lib.datafiles.build` makes those.

    Arguments:
        loader: reads the files.
        name: the data file.
        found: the schema files named so far, which the fields' `$ref`s add to.
    """
    own_schemas = base.lib.datafiles.schemas_of(loader.read(name), name)
    merged = loader.load(name)
    properties: JsonObject = {}
    required: list[JsonValue] = []
    for schema_name in dict.fromkeys(base.lib.datafiles.schemas_of(merged, name)):
        schema_file = loader.read(schema_name)
        wanted = base.lib.datafiles.as_names(schema_file.get("required", []), schema_name)
        for key, value in base.lib.datafiles.as_object(
            schema_file.get("properties", {}), schema_name
        ).items():
            if schema_name in own_schemas or key in merged:
                field = field_schema(schema_name, key, value, name, found)
                if key in merged and not holds_inheriting(merged[key]):
                    field["default"] = base.lib.datafiles.checked_part(merged[key])
                if key in merged or key in wanted:
                    required.append(key)
                properties[key] = field
    schema: JsonObject = {"title": base.lib.datafiles.class_name(name), "type": "object"}
    parents = base.lib.datafiles.parents_of(loader.read(name), name)
    if parents:
        schema["allOf"] = [{"$ref": reference(parent, name)} for parent in parents]
    if properties:
        schema["properties"] = properties
        schema["required"] = required
    return schema


def write_schemas(
    root: pathlib.Path, folders: tuple[str, ...], into: pathlib.Path
) -> dict[str, dict[str, bool]]:
    """Write a class schema for each data file in folders, and each schema file their fields
    name, into the folder into, at the same paths as in the repo. Returns the tool's extra
    template data, which marks the abstract files' classes."""
    loader = base.lib.datafiles.Loader(root)
    found: set[str] = set()
    abstract: dict[str, dict[str, bool]] = {}
    for name in data_file_names(root, folders):
        write_json(into / name, class_schema(loader, name, found))
        if loader.is_abstract(name):
            # The tool looks a class's extra data up by its schema's path first, which belongs
            # to one file, where two files' classes can share a name.
            abstract[f"{name}#"] = {"abstract": True}
    written: set[str] = set()
    while found - written:
        schema_name = sorted(found - written)[0]
        written.add(schema_name)
        schema = with_references(loader.read(schema_name), schema_name, found)
        write_json(into / schema_name, schema)
    return abstract


def write_json(path: pathlib.Path, values: JsonValue) -> None:
    """values written as JSON at path, making its folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values), encoding="utf-8")


def build(root: pathlib.Path, folders: tuple[str, ...] = DATA_FOLDERS) -> None:
    """Empty the folder, then build a frozen dataclass for each data file in folders, and write
    down what they were built from.

    Arguments:
        root: the repo's top folder, which the files' paths and the folder are counted from.
        folders: the folders whose data files become classes.
    """
    empty(root)
    with tempfile.TemporaryDirectory() as schema_folder:
        abstract = write_schemas(root, folders, pathlib.Path(schema_folder))
        datamodel_code_generator.generate(
            pathlib.Path(schema_folder),
            input_file_type=datamodel_code_generator.InputFileType.JsonSchema,
            output=root / FOLDER,
            output_model_type=datamodel_code_generator.DataModelType.DataclassesDataclass,
            frozen_dataclasses=True,
            keyword_only=True,
            custom_template_dir=TEMPLATES,
            extra_template_data=collections.defaultdict(dict, abstract),
            additional_imports=[
                "abc.ABC",
                "abc.abstractmethod",
                "base.lib.datafiles.freeze_fields",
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
    (root / FOLDER / "__init__.py").touch()
    (root / BUILT_FROM).write_text(fingerprint(root, folders), encoding="utf-8")
