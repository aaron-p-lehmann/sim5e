"""Tests of Echo House's attack rules (echo/docs/design/house_rules.md, "Attacks"): the defender
wins ties, and critical hits and fumbles are confirmed by a second roll. The hit tests use base's
checks on Echo House's own rules."""

import pytest

import base.lib.event_kinds
import base.lib.fight
import base.test.building
import echo.lib.attacks

pytestmark = [pytest.mark.attacks]

# Echo House's attack rules, here until data files hold them
ECHO_HOUSE_RULES = echo.lib.attacks.ConfirmedAttackRules(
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
    """A fight under Echo House's rules between an attacker with these rolls and a target, with a
    log of every publication."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    attacker = base.test.building.new_unit(core, "attacker", attacker_rolls)
    target = base.test.building.new_unit(core, "target", ())
    return base.lib.fight.Fight(core, ECHO_HOUSE_RULES, [attacker, target]), log


@pytest.mark.parametrize(
    ("attacker_rolls", "damage"),
    [
        # The confirming 11 + 5 = 16 beats armor class 15, so the d8 is rolled twice: 6 + 2 + 3
        ((20, 11, 6, 2), 11),
        # The confirming 10 + 5 = 15 ties, and the defender wins, so it's a plain hit: 6 + 3
        ((20, 10, 6), 9),
    ],
)
def test_a_natural_20_is_a_critical_hit_only_when_a_second_roll_hits(
    attacker_rolls: tuple[int, ...], damage: int
) -> None:
    """Either way the attack hits, and one confirming roll's modifiers are gathered."""
    fight, log = new_fight(attacker_rolls)
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - damage
    confirming = [
        entry.event
        for entry in log.publications()
        if isinstance(entry.event, base.lib.event_kinds.AttackModifiers)
        and entry.event.confirming
    ]
    assert len(confirming) == 1


@pytest.mark.parametrize(
    ("attacker_rolls", "fumble"),
    # The confirming 3 + 5 = 8 misses, so it's a fumble; the confirming 15 + 5 = 20 hits, so not
    [((1, 3), True), ((1, 15), False)],
)
def test_a_natural_1_is_a_fumble_only_when_a_second_roll_misses(
    attacker_rolls: tuple[int, ...], fumble: bool
) -> None:
    """The 1 misses either way; the confirming roll's attack and defense are gathered again
    before the Miss."""
    fight, log = new_fight(attacker_rolls)
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.MISS_EVENTS[:-1] + [
        "AttackModifiers",
        "DefenseModifiers",
        "Miss",
    ]
    miss = log.publications()[-1].event
    assert isinstance(miss, base.lib.event_kinds.Miss)
    assert miss.fumble is fumble
