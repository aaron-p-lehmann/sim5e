"""Tests of Echo House's attack rules (echo/docs/design/house_rules.md, "Attacks"): the defender
wins ties, and critical hits and fumbles are confirmed by a second roll. The hit tests use base's
checks on Echo House's own rules."""

import pytest

import base.lib.attacks
import base.lib.dice
import base.lib.event_kinds
import base.lib.fight
import base.test.building
import echo.lib.attacks

pytestmark = [pytest.mark.attacks]

# Echo House's attack rules, here until data files hold them
ECHO_HOUSE_RULES = base.lib.attacks.AttackRules(hit_margin=1)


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
    room = base.test.building.new_room(core)
    return base.lib.fight.Fight(core, ECHO_HOUSE_RULES, [attacker, target], room), log


def test_the_defender_wins_a_tie() -> None:
    """10 + 5 = 15 ties armor class 15, so the attack misses."""
    fight, log = new_fight((10,))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.MISS_EVENTS
    assert target.hit_points.current == 20


def test_a_confirmed_natural_20_is_a_critical_hit() -> None:
    """The confirming 11 + 5 = 16 beats armor class 15, so the d8 is rolled twice: 6 + 2 + 3."""
    fight, log = new_fight((20, 11, 6, 2))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.CRITICAL_HIT_EVENTS
    assert target.hit_points.current == 20 - 11


def test_an_unconfirmed_natural_20_is_a_plain_hit() -> None:
    """The confirming 10 + 5 = 15 ties, and the defender wins, so the 20 is a plain hit: 6 + 3."""
    fight, log = new_fight((20, 10, 6))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.CRITICAL_HIT_EVENTS
    assert target.hit_points.current == 20 - 9


@pytest.mark.parametrize(
    ("attacker_rolls", "fumble"),
    # The confirming 3 + 5 = 8 misses, so it's a fumble; the confirming 15 + 5 = 20 hits, so not
    [((1, 3), True), ((1, 15), False)],
)
def test_a_natural_1_is_a_fumble_only_when_a_second_roll_misses(
    attacker_rolls: tuple[int, ...], fumble: bool
) -> None:
    """The 1 misses either way. A confirmed fumble is said on the attacker's board as it hears
    the Miss."""
    fight, log = new_fight(attacker_rolls)
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    confirmed = ["FumbleConfirmed"] if fumble else []
    events = base.test.building.NATURAL_ONE_EVENTS
    assert log.kind_names() == events[:5] + confirmed + events[5:]
    assert target.hit_points.current == 20


@pytest.mark.parametrize(
    ("advantage", "disadvantage", "die", "hits"),
    # 3 + 5 = 8 misses armor class 15; 18 + 5 = 23 hits
    [(True, False, 3, False), (False, True, 18, True)],
)
def test_the_confirming_roll_is_one_die_whatever_the_first_roll_had(
    advantage: bool, disadvantage: bool, die: int, hits: bool
) -> None:
    """Advantage or disadvantage on the first roll doesn't carry over: the attacker's dice hold
    one roll, and the confirmation keeps it."""
    fight, _ = new_fight((die,))
    attacker, target = fight.initiative
    source = base.test.building.ListensForNothing(attacker)
    roll = base.lib.dice.RollModifiers(
        (5,), (source,) if advantage else (), (source,) if disadvantage else ()
    )
    defense = base.test.building.longsword_defense(attacker, target)
    assert echo.lib.attacks.is_confirming_hit(attacker, defense, roll) is hits


def test_a_natural_1_against_the_owner_isnt_its_fumble_to_confirm() -> None:
    """The target's own fumble rule hears the Miss on its board but rolls nothing: the target's
    dice hold no rolls, so a roll would fail the test. The attacker's own rule confirms its
    fumble with 3 + 5 = 8, once."""
    fight, log = new_fight((1, 3))
    attacker, target = fight.initiative
    target.add_subscription(echo.lib.attacks.ConfirmsFumbles(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    events = base.test.building.NATURAL_ONE_EVENTS
    assert log.kind_names() == events[:5] + ["FumbleConfirmed"] + events[5:]
