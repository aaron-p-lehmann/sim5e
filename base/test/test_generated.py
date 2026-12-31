"""Tests of base/lib/generated.py: which files the classes are built from, the fingerprint of all
of it, and the check at start that the classes are up to date. No classes are built here: the
build is tools/generated.py's, tested in tools/test/test_generated.py."""

import pathlib

import pytest

import base.lib.datafiles.values
import base.lib.generated
import base.test.building

pytestmark = [pytest.mark.generated]

FOLDERS = ("base/datafiles",)

FILES = {
    "base/datafiles/schemas/level.json": {"properties": {}},
    "base/datafiles/mixins/level.json": {"abstract": True},
    "base/datafiles/classes/sorcerer.json": {"hit_die": 6},
    "elsewhere/ignored.json": {},
}


def test_file_names_lists_every_json_file_in_the_folders_in_order(tmp_path: pathlib.Path) -> None:
    """Schema files too, which the classes also come from; a folder not named is left out."""
    base.test.building.write_files(tmp_path, FILES)
    assert base.lib.generated.file_names(tmp_path, FOLDERS) == [
        "base/datafiles/classes/sorcerer.json",
        "base/datafiles/mixins/level.json",
        "base/datafiles/schemas/level.json",
    ]


def test_data_file_names_leave_out_schema_files(tmp_path: pathlib.Path) -> None:
    """Only data files become classes; schema files are read through them."""
    base.test.building.write_files(tmp_path, FILES)
    assert base.lib.generated.data_file_names(tmp_path, FOLDERS) == [
        "base/datafiles/classes/sorcerer.json",
        "base/datafiles/mixins/level.json",
    ]


def test_fingerprint_changes_with_a_data_file_and_with_the_build(tmp_path: pathlib.Path) -> None:
    """The same files give the same fingerprint; a changed data file, or a changed file the build
    is made of, gives another."""
    base.test.building.write_files(tmp_path, {**FILES, "build.py": "first"})
    build_files = (tmp_path / "build.py",)
    first = base.lib.generated.fingerprint(tmp_path, FOLDERS, build_files)
    assert base.lib.generated.fingerprint(tmp_path, FOLDERS, build_files) == first
    base.test.building.write_files(tmp_path, {"base/datafiles/classes/sorcerer.json": {}})
    second = base.lib.generated.fingerprint(tmp_path, FOLDERS, build_files)
    assert second != first
    base.test.building.write_files(tmp_path, {"build.py": "second"})
    assert base.lib.generated.fingerprint(tmp_path, FOLDERS, build_files) != second


def test_classes_are_current_only_when_built_from_the_files_as_they_are(
    tmp_path: pathlib.Path,
) -> None:
    """With no record of a build they aren't; with the right fingerprint they are, and the
    start-up check passes; once a file changes it refuses them, saying how to rebuild."""
    base.test.building.write_files(tmp_path, FILES)
    assert not base.lib.generated.is_current(tmp_path, FOLDERS)
    (tmp_path / "generated").mkdir()
    (tmp_path / base.lib.generated.BUILT_FROM).write_text(
        base.lib.generated.fingerprint(tmp_path, FOLDERS), encoding="utf-8"
    )
    assert base.lib.generated.is_current(tmp_path, FOLDERS)
    base.lib.generated.check_current(tmp_path, FOLDERS)
    base.test.building.write_files(tmp_path, {"base/datafiles/classes/sorcerer.json": {}})
    assert not base.lib.generated.is_current(tmp_path, FOLDERS)
    with pytest.raises(base.lib.datafiles.values.DataFileError, match="tools.generated build"):
        base.lib.generated.check_current(tmp_path, FOLDERS)
