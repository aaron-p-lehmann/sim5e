"""Tests of Echo House's attack rules: defenders win ties, and a natural 1 is a fumble
(echo/docs/design/house_rules.md). They use base's checks on Echo House's own rules, read from
its data file."""

import pathlib

import pytest

import base.lib.datafiles
import base.lib.from_files
import base.test.building
import generated.base.attack_rules

pytestmark = [pytest.mark.attacks]

ROOT = pathlib.Path(__file__).parent.parent.parent
LOADER = base.lib.datafiles.Loader(ROOT)
ECHO_HOUSE_RULES = base.lib.from_files.attack_rules(
    base.lib.datafiles.DataFiles(
        LOADER, base.lib.datafiles.merged_schemas(LOADER, "base/datafiles/schemas")
    ).load_as("echo/datafiles/rules/attack_rules.json", generated.base.attack_rules.AttackRules)
)


@pytest.mark.parametrize(
    ("die", "total", "armor_class", "hits"),
    [(10, 15, 15, False), (10, 16, 15, True), (20, 21, 30, True), (1, 30, 15, False)],
)
def test_echo_house_rules_settle_a_hit(
    die: int, total: int, armor_class: int, hits: bool
) -> None:
    """The defender wins a tie, a total over the armor class hits, and a natural 20 and natural 1
    work as in the book."""
    base.test.building.check_hit(ECHO_HOUSE_RULES, die, total, armor_class, hits)


def test_echo_house_rules_make_a_natural_one_a_fumble() -> None:
    """Echo House has critical fumbles."""
    base.test.building.check_fumble(ECHO_HOUSE_RULES, 1, True)
