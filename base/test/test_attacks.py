"""Tests of base/lib/attacks.py's rules and of a unit's attack through the event pairs."""

import pytest

import base.lib.attacks
import base.lib.event_kinds
import base.lib.event_log
import base.lib.events
import base.lib.fight
import base.test.building

pytestmark = [pytest.mark.attacks]

ECHO_HOUSE_RULES = base.lib.attacks.AttackRules(
    ties_hit=False, critical_from=20, natural_one_misses=True, critical_fumbles=True
)

FIGHT_KINDS: list[type[base.lib.events.Event]] = [
    base.lib.event_kinds.AttackModifiers,
    base.lib.event_kinds.Attack,
    base.lib.event_kinds.Hit,
    base.lib.event_kinds.Miss,
]
UNIT_KINDS: list[type[base.lib.events.Event]] = [
    base.lib.event_kinds.DamageModifiers,
    base.lib.event_kinds.Damage,
    base.lib.event_kinds.SavingThrowModifiers,
    base.lib.event_kinds.SavingThrow,
    base.lib.event_kinds.ConcentrationEnd,
]


@pytest.mark.parametrize(
    ("rules", "die", "total", "armor_class", "hits"),
    [
        (base.test.building.BOOK_RULES, 10, 15, 15, True),
        (ECHO_HOUSE_RULES, 10, 15, 15, False),
        (base.test.building.BOOK_RULES, 10, 14, 15, False),
        (base.test.building.BOOK_RULES, 20, 21, 30, True),
        (base.test.building.BOOK_RULES, 1, 30, 15, False),
    ],
)
def test_attack_rules_settle_a_hit(
    rules: base.lib.attacks.AttackRules, die: int, total: int, armor_class: int, hits: bool
) -> None:
    """Ties under each table's rules, a plain miss, and the natural 20 and natural 1."""
    assert rules.hits(die, total, armor_class) is hits


@pytest.mark.parametrize(
    ("rules", "fumble"), [(base.test.building.BOOK_RULES, False), (ECHO_HOUSE_RULES, True)]
)
def test_a_natural_one_fumbles_only_where_fumbles_are_on(
    rules: base.lib.attacks.AttackRules, fumble: bool
) -> None:
    assert rules.is_fumble(1) is fumble


def new_fight(
    attacker_rolls: list[int], nesting_limit: int = 10
) -> tuple[base.lib.fight.Fight, base.lib.event_log.EventLog]:
    """A fight between an attacker with these rolls and a target, with a log of both boards. Both
    controllers say no past the nesting limit."""
    core = base.test.building.new_core(nesting_limit)
    settings = base.test.building.new_settings(False, False, False)
    attacker = base.test.building.new_unit(core, "attacker", attacker_rolls, settings)
    target = base.test.building.new_unit(core, "target", [], settings)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    log = base.lib.event_log.EventLog()
    log.watch(fight.board, FIGHT_KINDS)
    log.watch(target.board, UNIT_KINDS)
    return fight, log


def test_a_hit_goes_through_both_pairs_and_takes_off_hit_points() -> None:
    fight, log = new_fight([12, 6])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == ["AttackModifiers", "Attack", "Hit", "DamageModifiers", "Damage"]
    assert target.hit_points.current == 20 - 9


def test_a_miss_deals_no_damage() -> None:
    fight, log = new_fight([3])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == ["AttackModifiers", "Attack", "Miss"]
    assert target.hit_points.current == 20


def test_a_critical_hit_rolls_the_damage_dice_twice() -> None:
    fight, _ = new_fight([20, 6, 2])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 11


def test_an_attack_stopped_at_the_nesting_limit_does_nothing() -> None:
    fight, log = new_fight([], nesting_limit=0)
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert not log.events


def test_damage_stopped_at_the_nesting_limit_takes_off_nothing() -> None:
    fight, log = new_fight([], nesting_limit=0)
    attacker, target = fight.initiative
    attacker.deal_damage(target, "attack", base.test.building.LONGSWORD.damage, False)
    assert not log.events
    assert target.hit_points.current == 20
