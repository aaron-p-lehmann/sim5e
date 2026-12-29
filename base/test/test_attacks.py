"""Tests of base/lib/attacks.py's rules, and of a unit's attacks and saving throws through their
events: modifiers, roll, result."""

import collections.abc
import dataclasses

import pytest

import base.lib.attacks
import base.lib.event_kinds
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
) -> tuple[base.lib.fight.Fight, base.test.building.TestRecorder]:
    """A fight between an attacker and a target with these rolls, with a log of every
    publication."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    attacker = base.test.building.new_unit(core, "attacker", attacker_rolls)
    target = base.test.building.new_unit(core, "target", list(target_rolls))
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    return fight, log


def test_a_hit_publishes_the_attack_and_the_damage_and_takes_off_hit_points() -> None:
    fight, log = new_fight([12, 6])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.HIT_EVENTS
    assert target.hit_points.current == 20 - 9


def test_a_miss_deals_no_damage() -> None:
    """3 + 5 = 8 misses armor class 15, so the attack ends in a Miss and no damage."""
    fight, log = new_fight([3])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.MISS_EVENTS
    assert target.hit_points.current == 20


def test_a_critical_hit_rolls_the_damage_dice_twice() -> None:
    fight, _ = new_fight([20, 6, 2])
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 11


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsAfterSeeing(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Bardic Inspiration: it sees a saving throw's die before the outcome, and adds a
    d4 when the throw would otherwise fail."""

    def start(self) -> None:
        self.listen(
            self.owner.board,
            base.lib.event_kinds.SavingThrowAdjudication,
            self.saving_throw_adjudication,
        )

    def saving_throw_adjudication(
        self, event: base.lib.event_kinds.SavingThrowAdjudication
    ) -> bool:
        """Roll a d4 and add it if the throw falls short of the dc, and go on listening."""
        if event.total() < event.modifiers.dc:
            event.added.append(self.owner.dice.roll(4))
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class SucceedsInstead(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Legendary Resistance: when a saving throw fails, the unit succeeds instead."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.SavingThrow, self.saving_throw)

    def saving_throw(self, event: base.lib.event_kinds.SavingThrow) -> bool:
        """Turn a failure into a success, and go on listening."""
        if not event.roll_succeeded:
            event.successes_instead.append("Legendary Resistance")
        return True


def test_a_saving_throw_goes_through_modifiers_adjudication_and_outcome() -> None:
    """9 + 2 = 11 fails dc 12."""
    fight, log = new_fight([], [9])
    _, target = fight.initiative
    saving_throw = target.saving_throw("dexterity", 12)
    assert log.kind_names() == [
        "SavingThrowModifiers",
        "SavingThrowAdjudication",
        "SavingThrow",
    ]
    assert not saving_throw.is_success()


def test_a_die_added_before_the_outcome_counts_in_the_result() -> None:
    """9 + 2 = 11 falls short of dc 12; the d4 of 1, added after seeing the die, makes it 12."""
    fight, _ = new_fight([], [9, 1])
    _, target = fight.initiative
    target.add_subscription(AddsAfterSeeing(target))
    saving_throw = target.saving_throw("dexterity", 12)
    assert saving_throw.is_success()
    assert saving_throw.total == 12


def test_a_rule_can_turn_a_failed_saving_throw_into_a_success() -> None:
    """The failure is published once, Legendary Resistance adds its name, and the throw stands as
    a success."""
    fight, log = new_fight([], [9])
    _, target = fight.initiative
    target.add_subscription(SucceedsInstead(target))
    saving_throw = target.saving_throw("dexterity", 12)
    assert log.kind_names()[-1:] == ["SavingThrow"]
    assert not saving_throw.roll_succeeded
    assert saving_throw.is_success()
    assert saving_throw.successes_instead == ["Legendary Resistance"]
