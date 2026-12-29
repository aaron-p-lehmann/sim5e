"""Tests of base/lib/attacks.py's rules, and of a unit's attacks and saving throws through their
events: modifiers, roll, result."""

import collections.abc

import pytest

import base.lib.attacks
import base.lib.event_kinds
import base.lib.event_log
import base.lib.events
import base.lib.fight
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.attacks]

ECHO_HOUSE_RULES = base.lib.attacks.AttackRules(
    ties_hit=False, critical_from=20, natural_one_misses=True, critical_fumbles=True
)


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
    attacker_rolls: list[int],
    target_rolls: collections.abc.Sequence[int] = (),
    nesting_limit: int = 10,
) -> tuple[base.lib.fight.Fight, base.lib.event_log.EventLog]:
    """A fight between an attacker and a target with these rolls, with a log of every
    publication. Both controllers say no past the nesting limit."""
    log = base.lib.event_log.EventLog()
    core = base.test.building.new_core(nesting_limit, log)
    settings = base.test.building.new_settings(False)
    attacker = base.test.building.new_unit(core, "attacker", attacker_rolls, settings)
    target = base.test.building.new_unit(core, "target", list(target_rolls), settings)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    return fight, log


def test_a_hit_goes_through_both_pairs_and_takes_off_hit_points() -> None:
    fight, log = new_fight([12, 6])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == [
        "AttackModifiers",
        "AttackRoll",
        "Attack",
        "DamageModifiers",
        "Damage",
    ]
    assert target.hit_points.current == 20 - 9


def test_a_miss_deals_no_damage() -> None:
    fight, log = new_fight([3])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == ["AttackModifiers", "AttackRoll", "Attack", "Miss"]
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
    assert not log.entries


def test_damage_stopped_at_the_nesting_limit_takes_off_nothing() -> None:
    fight, log = new_fight([], nesting_limit=0)
    attacker, target = fight.initiative
    # Any event will do as the cause: nothing here checks it
    cause = base.lib.event_kinds.TurnStart(attacker)
    attacker.deal_damage(target, cause, base.test.building.LONGSWORD.damage, False)
    assert not log.entries
    assert target.hit_points.current == 20


class AddsAfterSeeing(base.lib.events.Subscription):
    """A rule like Bardic Inspiration: it sees a saving throw's die before the outcome, and adds a
    d4 when the throw would otherwise fail."""

    def __init__(self, unit: base.lib.unit.Unit) -> None:
        super().__init__(unit)
        self.unit = unit

    def start(self) -> None:
        self.listen(self.unit.board, base.lib.event_kinds.SavingThrowRoll, self.saving_throw_roll)

    def saving_throw_roll(self, event: base.lib.event_kinds.SavingThrowRoll) -> bool:
        """Add a d4 if the die and bonus fall short of the dc, and go on listening."""
        if event.die + event.bonus < event.modifiers.dc:
            event.added_dice.append(4)
        return True


class SucceedsInstead(base.lib.events.Subscription):
    """A rule like Legendary Resistance: when a saving throw fails, the unit succeeds instead."""

    def __init__(self, unit: base.lib.unit.Unit) -> None:
        super().__init__(unit)
        self.unit = unit

    def start(self) -> None:
        self.listen(self.unit.board, base.lib.event_kinds.SavingThrow, self.saving_throw)

    def saving_throw(self, event: base.lib.event_kinds.SavingThrow) -> bool:
        """Replace a failure with a success, and go on listening."""
        if not event.succeeded:
            self.unit.replace_saving_throw(event, True, "Legendary Resistance")
        return True


def test_a_saving_throw_goes_through_modifiers_roll_and_result() -> None:
    """9 + 2 = 11 fails dc 12."""
    fight, log = new_fight([], [9])
    _, target = fight.initiative
    saving_throw = target.saving_throw("dexterity", 12)
    assert log.kind_names() == ["SavingThrowModifiers", "SavingThrowRoll", "SavingThrow"]
    assert saving_throw is not None and not saving_throw.succeeded


def test_a_die_added_before_the_outcome_counts_in_the_result() -> None:
    """9 + 2 = 11 falls short of dc 12; the d4 of 1, added after seeing the die, makes it 12."""
    fight, _ = new_fight([], [9, 1])
    _, target = fight.initiative
    target.add_subscription(AddsAfterSeeing(target))
    saving_throw = target.saving_throw("dexterity", 12)
    assert saving_throw is not None and saving_throw.succeeded
    assert saving_throw.total == 12


def test_a_replaced_result_is_the_one_the_saving_throw_returns() -> None:
    """The failure is published, then its replacement, and the replacement is what stands."""
    fight, log = new_fight([], [9])
    _, target = fight.initiative
    target.add_subscription(SucceedsInstead(target))
    saving_throw = target.saving_throw("dexterity", 12)
    assert log.kind_names()[-2:] == ["SavingThrow", "SavingThrow"]
    assert saving_throw is not None and saving_throw.succeeded
    assert saving_throw.reason == "Legendary Resistance"
