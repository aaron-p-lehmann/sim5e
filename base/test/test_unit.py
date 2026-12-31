"""Tests of base/lib/unit.py's own parts: HitPoints, and each step of an attack on its own. Whole
attacks and saving throws are tested through their events, in test_attacks.py."""

import dataclasses

import pytest

import base.lib.dice
import base.lib.event_kinds
import base.lib.events
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.units]


@pytest.mark.parametrize(
    ("current", "temporary", "amount", "expected_current", "expected_temporary"),
    [(20, 5, 3, 20, 2), (20, 5, 8, 17, 0), (4, 0, 9, 0, 0)],
)
def test_hit_points_lose_temporary_first_and_stop_at_zero(
    current: int, temporary: int, amount: int, expected_current: int, expected_temporary: int
) -> None:
    hit_points = base.lib.unit.HitPoints(current, temporary)
    hit_points.lose(amount)
    assert (hit_points.current, hit_points.temporary) == (expected_current, expected_temporary)


# What each step of an attack publishes, tested one step at a time. The attacker and the target
# are new_fight's: armor class 15, and the attacker's longsword is +5 to hit.


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsToOwnAttackBonus(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like a magic weapon's +1: it adds to its owner's attack bonus and lowers its
    critical range to 19, while the modifiers are gathered."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Add 1 and a range from 19, and go on listening."""
        event.roll.bonuses.append(1)
        event.critical_from.append(19)
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsADie(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule that adds a die of its own to any d20s published on its owner's board, so a test
    can see the roller choose from what the rules left.

    Fields:
        die: the die it adds.
    """

    die: int

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.AttackCheckOrSave, self.dice_rolled)

    def dice_rolled(self, event: base.lib.event_kinds.AttackCheckOrSave) -> bool:
        """Add the die, and go on listening."""
        event.dice.append(self.die)
        return True


def test_gather_attack_modifiers_starts_the_gathering_on_the_attackers_board() -> None:
    """The gathering starts from the longsword's +5 and the book's 20, and a rule on the
    attacker's board adds to both. Nothing goes on the target's board."""
    fight, log = base.test.building.new_fight(())
    attacker, target = fight.initiative
    attacker.add_subscription(AddsToOwnAttackBonus(attacker))
    modifiers = attacker.gather_attack_modifiers(
        target, base.test.building.LONGSWORD, base.test.building.BOOK_RULES
    )
    assert base.test.building.published(log) == [("AttackModifiers", "unit:attacker-1")]
    assert (modifiers.attacker, modifiers.target) == (attacker, target)
    assert modifiers.roll.bonuses == [5, 1]
    assert modifiers.critical_from == [20, 19]
    assert modifiers.lowest_critical() == 19


def test_gather_defense_modifiers_goes_on_the_targets_board() -> None:
    """The defense starts with no armor class bonuses, holds the attack's modifiers, and is
    published on the target's board only."""
    fight, log = base.test.building.new_fight(())
    attacker, target = fight.initiative
    modifiers = base.test.building.longsword_defense(attacker, target).attack
    defense = attacker.gather_defense_modifiers(modifiers)
    assert base.test.building.published(log) == [("DefenseModifiers", "unit:target-1")]
    assert defense.attack is modifiers
    assert not defense.armor_class_bonuses


@pytest.mark.parametrize(("rule_die", "expected"), [(None, [7, 12]), (18, [7, 12, 18])])
def test_publish_attack_dice_returns_the_dice_as_the_rules_left_them(
    rule_die: int | None, expected: list[int]
) -> None:
    """The dice go on the attacker's board, and a rule there can add to them."""
    fight, log = base.test.building.new_fight(())
    attacker, _ = fight.initiative
    if rule_die is not None:
        attacker.add_subscription(AddsADie(attacker, rule_die))
    assert attacker.publish_attack_dice(base.test.building.LONGSWORD_ROLL, [7, 12]) == expected
    assert base.test.building.published(log) == [("AttackCheckOrSave", "unit:attacker-1")]


@pytest.mark.parametrize(("rule_die", "expected"), [(None, 12), (3, 3), (18, 12)])
def test_offer_attack_die_returns_the_lowest_the_targets_rules_left(
    rule_die: int | None, expected: int
) -> None:
    """The chosen 12 goes on the target's board. A rule there that adds a lower die wins, and
    one that adds a higher die doesn't, since the target's rules are on its side."""
    fight, log = base.test.building.new_fight(())
    attacker, target = fight.initiative
    if rule_die is not None:
        target.add_subscription(AddsADie(target, rule_die))
    assert attacker.offer_attack_die(target, base.test.building.LONGSWORD_ROLL, 12) == expected
    assert base.test.building.published(log) == [("AttackCheckOrSave", "unit:target-1")]


@pytest.mark.parametrize(
    ("die", "critical_from", "outcome", "adjudicated"),
    [
        (1, 20, base.lib.event_kinds.HitOutcome.MISS, False),
        (20, 20, base.lib.event_kinds.HitOutcome.CRITICAL_HIT, False),
        (19, 19, base.lib.event_kinds.HitOutcome.CRITICAL_HIT, False),
        # 19 + 5 = 24 against armor class 15
        (19, 20, base.lib.event_kinds.HitOutcome.HIT, True),
        # 10 + 5 = 15 ties armor class 15, which hits by the book
        (10, 20, base.lib.event_kinds.HitOutcome.HIT, True),
        (9, 20, base.lib.event_kinds.HitOutcome.MISS, True),
    ],
)
def test_settle_attack_settles_by_the_die_or_the_adjudication(
    die: int, critical_from: int, outcome: base.lib.event_kinds.HitOutcome, adjudicated: bool
) -> None:
    """A 1 and a die in the critical range are settled with no adjudication; any other die is
    adjudicated. The outcome isn't published."""
    fight, log = base.test.building.new_fight(())
    attacker, target = fight.initiative
    defense = base.test.building.longsword_defense(attacker, target, critical_from)
    potential_hit = attacker.settle_attack(defense, base.test.building.LONGSWORD_ROLL, die)
    assert (potential_hit.die, potential_hit.outcome) == (die, outcome)
    assert (potential_hit.modifiers, potential_hit.defense) == (defense.attack, defense)
    adjudications = [
        ("AttackAdjudication", "unit:attacker-1"),
        ("AttackAdjudication", "unit:target-1"),
    ]
    assert base.test.building.published(log) == (adjudications if adjudicated else [])


@pytest.mark.parametrize(
    ("die", "outcome", "expected"),
    [
        (12, base.lib.event_kinds.HitOutcome.HIT, ["PotentialHit", "PotentialHit"]),
        (20, base.lib.event_kinds.HitOutcome.CRITICAL_HIT, ["PotentialHit", "PotentialHit"]),
        (9, base.lib.event_kinds.HitOutcome.MISS, ["Miss", "Miss"]),
        (1, base.lib.event_kinds.HitOutcome.MISS, ["Fumble", "Miss", "Miss"]),
    ],
)
def test_publish_attack_outcome_publishes_a_hit_or_a_miss_on_both_boards(
    die: int, outcome: base.lib.event_kinds.HitOutcome, expected: list[str]
) -> None:
    """A hit goes out as the PotentialHit and a miss as a Miss, each on the attacker's board and
    then the target's; a 1 publishes Fumble on the attacker's board first."""
    fight, log = base.test.building.new_fight(())
    attacker, target = fight.initiative
    defense = base.test.building.longsword_defense(attacker, target)
    potential_hit = base.lib.event_kinds.PotentialHit(
        defense.attack, defense, base.test.building.LONGSWORD_ROLL, die, outcome, [], []
    )
    attacker.publish_attack_outcome(potential_hit)
    boards = ["unit:attacker-1"] * (len(expected) - 1) + ["unit:target-1"]
    assert base.test.building.published(log) == list(zip(expected, boards))


def test_adjudicate_starts_from_the_targets_armor_class_and_the_defenses_bonuses() -> None:
    """Armor class 15 and cover's 2 make 17, so 11 + 5 = 16 misses. The adjudication goes on the
    attacker's board, then the target's."""
    fight, log = base.test.building.new_fight(())
    attacker, target = fight.initiative
    defense = base.test.building.longsword_defense(attacker, target)
    defense.armor_class_bonuses.append(2)
    assert not attacker.adjudicate(defense, base.test.building.LONGSWORD_ROLL, 11)
    adjudication = log.publications()[0].event
    assert isinstance(adjudication, base.lib.event_kinds.AttackAdjudication)
    assert (adjudication.armor_class, adjudication.total(), adjudication.margin()) == (17, 16, -1)
    assert base.test.building.published(log) == [
        ("AttackAdjudication", "unit:attacker-1"),
        ("AttackAdjudication", "unit:target-1"),
    ]
