"""The dataclasses built from the schemas (base/docs/design/data_files.md, section 2). They're
built when the program starts, from the merged schemas, into the git-ignored `generated` folder,
and never checked in: "Checking in generated code is bad." Each build empties the folder first,
so nothing runs against old classes. A schema becomes a module of the same name, and each object
in it a dataclass named by its `title`: the unit schema is generated.base.unit, its unit
generated.base.unit.Unit."""

import json
import pathlib
import shutil
import tempfile

import datamodel_code_generator

import base.lib.datafiles

# Where the dataclasses go, from the repo's top folder. Both are packages, so the code imports
# generated.base.unit like any other module.
FOLDER = "generated"
BASE_FOLDER = "generated/base"


def empty(root: pathlib.Path) -> None:
    """Take away every dataclass built before, so a build or a check never sees old ones."""
    shutil.rmtree(root / FOLDER, ignore_errors=True)


def build(root: pathlib.Path) -> None:
    """Empty the folder, then build a dataclass module from each of base's merged schemas.

    Arguments:
        root: the repo's top folder, which the schemas' paths and the folder are counted from.
    """
    empty(root)
    loader = base.lib.datafiles.Loader(root)
    schemas = base.lib.datafiles.merged_schemas(loader, "base/datafiles/schemas")
    with tempfile.TemporaryDirectory() as merged_folder:
        for name, schema in schemas.items():
            path = pathlib.Path(merged_folder) / f"{name}.json"
            path.write_text(json.dumps(schema), encoding="utf-8")
        datamodel_code_generator.generate(
            pathlib.Path(merged_folder),
            input_file_type=datamodel_code_generator.InputFileType.JsonSchema,
            output=root / BASE_FOLDER,
            output_model_type=datamodel_code_generator.DataModelType.DataclassesDataclass,
            dataclass_arguments={"frozen": True, "slots": True, "kw_only": True},
            target_python_version=datamodel_code_generator.PythonVersion.PY_315,
            use_standard_collections=True,
            use_union_operator=True,
            use_title_as_name=True,
            disable_timestamp=True,
            formatters=[datamodel_code_generator.Formatter.BUILTIN],
        )
    (root / FOLDER / "__init__.py").write_text("", encoding="utf-8")
