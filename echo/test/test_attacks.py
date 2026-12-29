"""Tests of Echo House's attack rules (echo/docs/design/house_rules.md, "Attacks"): the defender
wins ties, and critical hits and fumbles are confirmed by a second roll. The hit tests use base's
checks on Echo House's own rules."""

import pytest

import base.lib.attacks
import base.lib.event_kinds
import base.lib.fight
import base.test.building
import echo.lib.attacks

pytestmark = [pytest.mark.attacks]

# Echo House's attack rules, here until data files hold them
ECHO_HOUSE_RULES = base.lib.attacks.AttackRules(
    hit_margin=1, critical_from=20, natural_one_misses=True
)


@pytest.mark.parametrize(
    ("die", "margin", "hits"),
    [(10, 0, False), (10, 1, True), (20, -9, True), (1, 15, False)],
)
def test_echo_house_rules_settle_a_hit(die: int, margin: int, hits: bool) -> None:
    """The defender wins a tie (a margin of 0), a margin above 0 hits, and a natural 20 and
    natural 1 work as in the book."""
    base.test.building.check_hit(ECHO_HOUSE_RULES, die, margin, hits)


def new_fight(
    attacker_rolls: tuple[int, ...],
) -> tuple[base.lib.fight.Fight, base.test.building.TestRecorder]:
    """A fight under Echo House's rules between an attacker with these rolls, which has Echo
    House's confirming rules, and a target, with a log of every publication."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    attacker = base.test.building.new_unit(core, "attacker", attacker_rolls)
    attacker.add_subscription(echo.lib.attacks.ConfirmsCriticalHits(attacker))
    attacker.add_subscription(echo.lib.attacks.ConfirmsFumbles(attacker))
    target = base.test.building.new_unit(core, "target", ())
    return base.lib.fight.Fight(core, ECHO_HOUSE_RULES, [attacker, target]), log


def test_a_confirmed_natural_20_is_a_critical_hit() -> None:
    """The confirming 11 + 5 = 16 beats armor class 15, so the d8 is rolled twice: 6 + 2 + 3."""
    fight, log = new_fight((20, 11, 6, 2))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.CRITICAL_HIT_EVENTS
    assert target.hit_points.current == 20 - 11


def test_an_unconfirmed_natural_20_is_a_plain_hit() -> None:
    """The confirming 10 + 5 = 15 ties, and the defender wins, so the 20 is adjudicated as a
    plain hit: 6 + 3."""
    fight, log = new_fight((20, 10, 6))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == ["AttackModifiers", "DefenseModifiers", "CriticalHit"] + (
        base.test.building.HIT_EVENTS[2:]
    )
    assert target.hit_points.current == 20 - 9


@pytest.mark.parametrize(
    ("attacker_rolls", "fumble"),
    # The confirming 3 + 5 = 8 misses, so it's a fumble; the confirming 15 + 5 = 20 hits, so not
    [((1, 3), True), ((1, 15), False)],
)
def test_a_natural_1_is_a_fumble_only_when_a_second_roll_misses(
    attacker_rolls: tuple[int, ...], fumble: bool
) -> None:
    """The 1 misses either way. A fumble is said on the attacker's board as it hears its Miss,
    before the target's board hears it."""
    fight, log = new_fight(attacker_rolls)
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    fumbles = ["Fumble"] if fumble else []
    assert log.kind_names() == base.test.building.MISS_EVENTS[:-1] + fumbles + ["Miss"]
    assert target.hit_points.current == 20
