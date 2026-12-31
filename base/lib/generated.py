"""Where the classes generated from the data files are, and the check the program makes at start
that they're up to date (base/docs/design/data_files.md, section 2). Every data file becomes its
own frozen dataclass, built by tools/generated.py as a step of its own before the program runs,
like compiling, into the git-ignored `generated` folder: "Checking in generated code is bad."
The build writes down what it was built from, and this module compares that with the files as
they are now. It doesn't need the build's own libraries, which only tools/generated.py imports.
"""

import hashlib
import pathlib

import base.lib.datafiles.values

# The package the classes are built into, as a folder in the repo's top folder, and the file that
# says what they were built from. base/datafiles/classes/sorcerer.json's class is
# generated.base.datafiles.classes.sorcerer.Sorcerer.
PACKAGE = "generated"
BUILT_FROM = f"{PACKAGE}/built_from.txt"

# The folders whose data files become classes, from the repo's top folder.
DATA_FOLDERS = ("base/datafiles", "echo/datafiles")

# What the build itself is made of, so a change to it makes the classes out of date too: its
# code, its copy of the generator's template, and pyproject.toml, which pins the generator's
# version.
REPO = pathlib.Path(__file__).resolve().parents[2]
BUILD_FILES = (
    REPO / "tools/generated.py",
    REPO / "tools/templates/dataclass.jinja2",
    REPO / "pyproject.toml",
)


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
        name
        for name in file_names(root, folders)
        if not base.lib.datafiles.values.is_schema_file(name)
    ]


def fingerprint(
    root: pathlib.Path,
    folders: tuple[str, ...],
    build_files: tuple[pathlib.Path, ...] = BUILD_FILES,
) -> str:
    """A digest of everything the classes are built from, so a change to any of it makes the
    classes out of date.

    Arguments:
        root: the repo's top folder, which the data files' paths are counted from.
        folders: the folders whose data files and schema files the classes come from; each
            file's name and what it holds count.
        build_files: what the build itself is made of; what each holds counts.
    """
    digest = hashlib.sha256()
    for name in file_names(root, folders):
        digest.update(name.encode())
        digest.update((root / name).read_bytes())
    for path in build_files:
        digest.update(path.read_bytes())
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
        raise base.lib.datafiles.values.DataFileError(
            "the classes are older than the data files: run python3 -m tools.generated build"
        )
