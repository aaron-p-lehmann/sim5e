"""Tests of tools/generated.py and the build it runs (base/lib/generated.py): building the
dataclasses from merged schemas, and emptying the folder before each build. Each test builds
into its own folder, from a copy of base's schemas."""

import pathlib
import shutil

import pytest

import base.lib.generated
import tools.generated

pytestmark = [pytest.mark.generated]

ROOT = pathlib.Path(__file__).parent.parent.parent


def copy_schemas(folder: pathlib.Path) -> None:
    """Copy base's schemas into folder, at the same path as in the repo."""
    shutil.copytree(ROOT / "base/datafiles/schemas", folder / "base/datafiles/schemas")


def test_build_makes_a_module_for_each_schema_with_inherited_fields(
    tmp_path: pathlib.Path,
) -> None:
    """Shield's schema inherits the reaction option's name, so its dataclass has both fields."""
    copy_schemas(tmp_path)
    base.lib.generated.build(tmp_path)
    shield = (tmp_path / "generated/base/shield.py").read_text(encoding="utf-8")
    assert "    name: Literal['Shield']\n    use_when_hit: bool\n" in shield
    assert (tmp_path / "generated/__init__.py").exists()


def test_build_takes_away_classes_from_schemas_that_are_gone(tmp_path: pathlib.Path) -> None:
    """A module left from an old schema doesn't survive the next build."""
    copy_schemas(tmp_path)
    (tmp_path / "generated/base").mkdir(parents=True)
    (tmp_path / "generated/base/old_schema.py").write_text("", encoding="utf-8")
    base.lib.generated.build(tmp_path)
    assert not (tmp_path / "generated/base/old_schema.py").exists()


@pytest.mark.parametrize(
    ("arguments", "status", "left"), [(["clean"], 0, False), (["build"], 0, True), ([], 2, True)]
)
def test_main_cleans_or_builds_as_asked(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    status: int,
    left: bool,
) -> None:
    """clean leaves no generated folder, build leaves one, and anything else is refused, changing
    nothing."""
    copy_schemas(tmp_path)
    base.lib.generated.build(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert tools.generated.main(arguments) == status
    assert (tmp_path / "generated/base/unit.py").exists() is left
