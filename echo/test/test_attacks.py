"""Tests of Echo House's attack rules: defenders win ties, and a natural 1 is a fumble
(echo/docs/design/house_rules.md). They use base's checks on Echo House's own rules."""

import pytest

import base.lib.attacks
import base.test.building

pytestmark = [pytest.mark.attacks]

# Echo House's attack rules, here until data files hold them
ECHO_HOUSE_RULES = base.lib.attacks.AttackRules(
    ties_hit=False, critical_from=20, natural_one_misses=True, critical_fumbles=True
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
