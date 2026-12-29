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
    ("die", "margin", "hits"),
    [(10, 0, False), (10, 1, True), (20, -9, True), (1, 15, False)],
)
def test_echo_house_rules_settle_a_hit(die: int, margin: int, hits: bool) -> None:
    """The defender wins a tie (a margin of 0), a margin above 0 hits, and a natural 20 and
    natural 1 work as in the book."""
    base.test.building.check_hit(ECHO_HOUSE_RULES, die, margin, hits)


def test_echo_house_rules_make_a_natural_one_a_fumble() -> None:
    """Echo House has critical fumbles."""
    base.test.building.check_fumble(ECHO_HOUSE_RULES, 1, True)
