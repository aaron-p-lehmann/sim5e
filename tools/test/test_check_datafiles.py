"""Tests of tools/check_datafiles.py: checking every data file, as `tox -e lint` does. Each test
builds the classes in its own folder, from small files it writes itself."""

import pathlib

import pytest

import base.test.building
import tools.check_datafiles
import tools.test.building

pytestmark = [pytest.mark.check_datafiles]

FILES = tools.test.building.FILES
FOLDERS = tools.test.building.FOLDERS
SORCERER = "base/datafiles/classes/sorcerer.json"


def test_problems_lists_every_file_that_fails(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The level mixin passes without the hit die it leaves to its children; a sorcerer with a
    hit die the schema doesn't allow fails, naming the file and the field."""
    base.test.building.write_files(tmp_path, FILES)
    tools.test.building.use_classes_built_in(tmp_path, monkeypatch)
    assert not tools.check_datafiles.problems(tmp_path, FOLDERS)
    base.test.building.write_files(tmp_path, {SORCERER: {**FILES[SORCERER], "hit_die": 7}})
    found = tools.check_datafiles.problems(tmp_path, FOLDERS)
    assert len(found) == 1
    assert found[0].startswith(f"{SORCERER}/hit_die: 7 is not one of")


def test_problems_makes_each_file_so_an_abstract_parent_fails(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry inheriting the abstract level mixin passes the schemas, but can't be made, so
    lint names it with what to do."""
    base.test.building.write_files(
        tmp_path,
        {
            **FILES,
            "base/datafiles/schemas/stack.json": {
                "properties": {"levels": {"items": {"$ref": "base/datafiles/mixins/level.json"}}}
            },
            "base/datafiles/iver.json": {
                "schema": ["base/datafiles/schemas/stack.json"],
                "levels": [{"inherits": ["base/datafiles/mixins/level.json"], "hit_die": 6}],
            },
        },
    )
    tools.test.building.use_classes_built_in(tmp_path, monkeypatch)
    assert tools.check_datafiles.problems(tmp_path, FOLDERS) == [
        "base/datafiles/iver.json/levels/0: base/datafiles/mixins/level.json is abstract, so "
        "nothing can be made of it alone; inherit a file that inherits it, such as "
        "base/datafiles/default_monsters/goblin.json"
    ]


@pytest.mark.parametrize(("hit_die", "status"), [(6, 0), (7, 1)])
def test_main_fails_only_when_a_file_does(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, hit_die: int, status: int
) -> None:
    """The lint step's exit code: 0 when every file passes, 1 when any fails."""
    sorcerer = {**FILES[SORCERER], "hit_die": hit_die}
    base.test.building.write_files(tmp_path, {**FILES, SORCERER: sorcerer})
    tools.test.building.use_classes_built_in(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert tools.check_datafiles.main() == status
