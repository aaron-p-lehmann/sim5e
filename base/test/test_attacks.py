"""Tests of base/lib/attacks.py's rules, and of a unit's attacks and saving throws through their
events: modifiers, dice, adjudication, outcome."""

import collections.abc
import dataclasses

import pytest

import base.lib.attacks
import base.lib.damage
import base.lib.event_log
import base.lib.event_kinds
import base.lib.events
import base.lib.fight
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.attacks]


def test_a_tie_hits_by_the_book() -> None:
    """10 + 5 = 15 ties armor class 15, and the book's attacker wins a tie: 6 + 3."""
    fight, log = base.test.building.new_fight((10, 6))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.HIT_EVENTS
    assert target.hit_points.current == 20 - 9


def test_a_hit_publishes_the_attack_and_the_damage_and_takes_off_hit_points() -> None:
    fight, log = base.test.building.new_fight((12, 6))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.HIT_EVENTS
    assert target.hit_points.current == 20 - 9


def test_a_miss_deals_no_damage() -> None:
    """3 + 5 = 8 misses armor class 15, so the attack ends in a Miss and no damage."""
    fight, log = base.test.building.new_fight((3,))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.MISS_EVENTS
    assert target.hit_points.current == 20


def test_the_book_rules_make_a_natural_one_a_plain_miss() -> None:
    """A 1 misses with no adjudication, and the book does nothing more."""
    fight, log = base.test.building.new_fight((1,))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.NATURAL_ONE_EVENTS


def test_a_critical_hit_rolls_the_damage_dice_twice() -> None:
    """The 20 is a critical hit with no adjudication: the d8 is rolled twice, 6 + 2 + 3."""
    fight, log = base.test.building.new_fight((20, 6, 2))
    attacker, target = fight.initiative
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.CRITICAL_HIT_EVENTS
    assert target.hit_points.current == 20 - 11


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class MakesCriticalHitsAgainstItPlain(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like adamantine armor: a critical hit against its owner is a plain hit."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.PotentialHit, self.potential_hit)

    def potential_hit(self, event: base.lib.event_kinds.PotentialHit) -> bool:
        """Make a critical hit against the owner a plain one, and go on listening."""
        if event.modifiers.target is self.owner:
            event.outcome = base.lib.event_kinds.HitOutcome.HIT
        return True


def test_a_critical_hit_a_rule_makes_plain_is_a_plain_hit() -> None:
    """The 20 still hits with no adjudication, and the d8 is rolled once: 6 + 3."""
    fight, log = base.test.building.new_fight((20, 6))
    attacker, target = fight.initiative
    target.add_subscription(MakesCriticalHitsAgainstItPlain(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.CRITICAL_HIT_EVENTS
    assert target.hit_points.current == 20 - 9


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class WidensOwnCriticalRange(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Improved Critical: its owner's melee attacks are critical hits on a 19 or 20.
    (The real one covers weapon attacks; a melee attack stands in for one here.)"""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Give the owner's melee attack a critical range from 19, and go on listening."""
        if event.to_hit_attack.melee:
            event.critical_from = min(event.critical_from, 19)
        return True


@pytest.mark.parametrize(
    ("widened", "rolls", "events", "hit_points"),
    [
        # The 19 is a critical hit with no adjudication: the d8 is rolled twice, 6 + 2 + 3
        (True, (19, 6, 2), base.test.building.CRITICAL_HIT_EVENTS, 20 - 11),
        # Without the rule the 19 is adjudicated: 19 + 5 = 24 hits for 6 + 3
        (False, (19, 6), base.test.building.HIT_EVENTS, 20 - 9),
    ],
)
def test_a_rule_can_widen_the_critical_range(
    widened: bool, rolls: tuple[int, ...], events: list[str], hit_points: int
) -> None:
    """A rule that widens its owner's critical range makes a 19 a critical hit."""
    fight, log = base.test.building.new_fight(rolls)
    attacker, target = fight.initiative
    if widened:
        attacker.add_subscription(WidensOwnCriticalRange(attacker))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == events
    assert target.hit_points.current == hit_points


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class TakesTheHighestOfAnotherDie(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Lucky on its owner's own roll: it rolls another d20 and makes every die the
    highest of them all, so the one chosen is that one, with disadvantage or without."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.AttackCheckOrSave, self.dice_rolled)

    def dice_rolled(self, event: base.lib.event_kinds.AttackCheckOrSave) -> bool:
        """Change the owner's own dice, and go on listening."""
        if event.roller is self.owner:
            highest = max(event.dice + [self.owner.dice.roll(20)])
            event.dice = [highest] * len(event.dice)
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class TakesTheLowestOfAnotherDie(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Lucky when its owner is attacked: it rolls another d20, and the attack uses
    the lower of it and the attacker's die."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.AttackCheckOrSave, self.dice_rolled)

    def dice_rolled(self, event: base.lib.event_kinds.AttackCheckOrSave) -> bool:
        """Change the die of an attack against the owner, and go on listening."""
        if event.roller is not self.owner:
            event.dice = [min(event.dice + [self.owner.dice.roll(20)])]
        return True


def test_the_attackers_rule_can_change_its_dice_before_it_chooses() -> None:
    """With disadvantage the attacker rolls 3 and 4, and the rule's 12 makes both 12: 12 + 5 = 17
    hits armor class 15 for 6 + 3."""
    fight, log = base.test.building.new_fight((3, 4, 12, 6))
    attacker, target = fight.initiative
    target.add_subscription(GivesDisadvantageWhenAttacked(target))
    attacker.add_subscription(TakesTheHighestOfAnotherDie(attacker))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.HIT_EVENTS
    assert target.hit_points.current == 20 - 9


def test_the_targets_rule_can_change_the_chosen_die() -> None:
    """The attacker's 12 would hit, but the target's rule rolls 4, and 4 + 5 = 9 misses."""
    fight, log = base.test.building.new_fight((12,), (4,))
    attacker, target = fight.initiative
    target.add_subscription(TakesTheLowestOfAnotherDie(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    adjudication = log.publications()[4].event
    assert isinstance(adjudication, base.lib.event_kinds.AttackAdjudication)
    assert adjudication.die == 4
    assert log.kind_names() == base.test.building.MISS_EVENTS


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AsksForARerollOnce(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Silvery Barbs, used once: when an attack against its owner hits, the attacker
    rolls again and uses the lower die. It stops listening once used."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.PotentialHit, self.potential_hit)

    def potential_hit(self, event: base.lib.event_kinds.PotentialHit) -> bool:
        """Ask for a reroll of a hit against the owner. Goes on listening until it has."""
        used = event.modifiers.target is self.owner
        if used:
            event.reroll = True
        return not used


# What the reroll publishes after the first hit's PotentialHit: its die on the attacker's board
# and the lower die on the target's, its own adjudication, then a miss
REROLL_MISS_EVENTS = base.test.building.MISS_EVENTS[2:]
# Or the same dice and adjudication, then a hit and its damage
REROLL_HIT_EVENTS = base.test.building.HIT_EVENTS[2:]


@pytest.mark.parametrize(
    ("attacker_rolls", "reroll_events", "hit_points"),
    [
        # The reroll's 4 is lower: 4 + 5 = 9 misses
        ((12, 4), REROLL_MISS_EVENTS, 20),
        # The 12 is lower than the reroll's 18, so it hits again, for 6 + 3
        ((12, 18, 6), REROLL_HIT_EVENTS, 20 - 9),
    ],
)
def test_a_reroll_settles_the_attack_again_from_the_lower_die(
    attacker_rolls: tuple[int, ...], reroll_events: list[str], hit_points: int
) -> None:
    """The first 12 + 5 = 17 hits armor class 15, and the target's rule asks for a reroll. The
    attacker rolls one d20, both boards get a chance at the dice again, and the attack is settled
    again from the lower of it and the first die, with the same modifiers."""
    fight, log = base.test.building.new_fight(attacker_rolls)
    attacker, target = fight.initiative
    target.add_subscription(AsksForARerollOnce(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    first_hit = base.test.building.HIT_EVENTS[:8]
    assert log.kind_names() == first_hit + reroll_events
    assert target.hit_points.current == hit_points


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsToOwnAttack(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Bardic Inspiration on an attack: the attacker sees its d20 before the outcome,
    and rolls and adds a d4 when the attack would otherwise miss."""

    def start(self) -> None:
        self.listen(
            self.owner.board, base.lib.event_kinds.AttackAdjudication, self.attack_adjudication
        )

    def attack_adjudication(self, event: base.lib.event_kinds.AttackAdjudication) -> bool:
        """Add a d4 to the owner's own attack if it would miss as things stand, and go on
        listening."""
        if event.modifiers.attacker is self.owner and not event.is_hit():
            event.added.append(self.owner.dice.roll(4))
        return True


def test_a_die_the_attacker_adds_after_the_roll_turns_a_miss_into_a_hit() -> None:
    """9 + 5 = 14 misses armor class 15; the d4 of 1 makes it 15, which hits for 6 + 3."""
    fight, _ = base.test.building.new_fight((9, 1, 6))
    attacker, target = fight.initiative
    attacker.add_subscription(AddsToOwnAttack(attacker))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 9


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsARolledDieBeforeTheRoll(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Bless: its owner's attacks add a d4, which the rule rolls itself with its
    owner's dice while the attack's modifiers are gathered."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Roll a d4 and add it to the owner's attack, and go on listening."""
        event.roll.bonuses.append(self.owner.dice.roll(4))
        return True


def test_a_rule_rolls_its_own_die_into_the_bonus_before_the_roll() -> None:
    """The d4 of 3 is rolled before the d20: 3 + 7 + 5 = 15 hits armor class 15 for 6 + 3."""
    fight, log = base.test.building.new_fight((3, 7, 6))
    attacker, target = fight.initiative
    attacker.add_subscription(AddsARolledDieBeforeTheRoll(attacker))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    adjudication = log.publications()[4].event
    assert isinstance(adjudication, base.lib.event_kinds.AttackAdjudication)
    assert (adjudication.die, adjudication.roll.bonus()) == (7, 8)
    assert target.hit_points.current == 20 - 9


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class GivesDisadvantageWhenAttacked(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like the Dodge action: attacks against its owner have disadvantage. The defense's
    modifiers are gathered on the target's board, before the die is rolled, so it listens on its
    owner's board."""

    def start(self) -> None:
        self.listen(
            self.owner.board, base.lib.event_kinds.DefenseModifiers, self.defense_modifiers
        )

    def defense_modifiers(self, event: base.lib.event_kinds.DefenseModifiers) -> bool:
        """Give the attack against the owner disadvantage, and go on listening."""
        event.attack.roll.disadvantage.append(self)
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class GivesCover(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like half cover: attacks against its owner meet 2 more armor class, decided before
    the die is rolled."""

    def start(self) -> None:
        self.listen(
            self.owner.board, base.lib.event_kinds.DefenseModifiers, self.defense_modifiers
        )

    def defense_modifiers(self, event: base.lib.event_kinds.DefenseModifiers) -> bool:
        """Add 2 to the owner's armor class, and go on listening."""
        event.armor_class_bonuses.append(2)
        return True


def test_the_defenses_bonus_before_the_roll_starts_the_adjudications_armor_class() -> None:
    """Cover makes armor class 15 into 17 before the die is rolled, so 11 + 5 = 16 misses."""
    fight, log = base.test.building.new_fight((11,))
    attacker, target = fight.initiative
    target.add_subscription(GivesCover(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    adjudication = log.publications()[4].event
    assert isinstance(adjudication, base.lib.event_kinds.AttackAdjudication)
    assert (adjudication.armor_class, adjudication.margin()) == (17, -1)
    assert log.kind_names() == base.test.building.MISS_EVENTS


def test_the_targets_rules_can_give_disadvantage_before_the_roll() -> None:
    """With disadvantage the attacker rolls 12 and 3 and takes the 3: 3 + 5 = 8 misses armor
    class 15."""
    fight, log = base.test.building.new_fight((12, 3))
    attacker, target = fight.initiative
    dodging = GivesDisadvantageWhenAttacked(target)
    target.add_subscription(dodging)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    adjudication = log.publications()[4].event
    assert isinstance(adjudication, base.lib.event_kinds.AttackAdjudication)
    assert adjudication.roll.disadvantage == (dodging,)
    assert log.kind_names() == base.test.building.MISS_EVENTS


def test_a_rule_on_the_targets_side_ignores_its_owners_own_attacks() -> None:
    """The defense of the owner's own attack is gathered on its target's board, not the owner's,
    so the rule doesn't hear it: the attacker's 12 + 5 = 17 hits armor class 15 for 6 + 3."""
    fight, _ = base.test.building.new_fight((12, 6))
    attacker, target = fight.initiative
    attacker.add_subscription(GivesDisadvantageWhenAttacked(attacker))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 9


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class RaisesArmorClassAgainstAHit(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Shield: when an attack against its owner would hit as things stand, it adds
    5 to the owner's armor class. It keeps the 5 it added in added, so a test can see whether it
    acted."""

    added: list[int] = dataclasses.field(default_factory=list, init=False)

    def start(self) -> None:
        self.listen(
            self.owner.board, base.lib.event_kinds.AttackAdjudication, self.attack_adjudication
        )

    def attack_adjudication(self, event: base.lib.event_kinds.AttackAdjudication) -> bool:
        """Raise the owner's armor class by 5 if the attack against it would hit, and go on
        listening."""
        if event.modifiers.target is self.owner and event.is_hit():
            event.armor_class_bonuses.append(5)
            self.added.append(5)
        return True


def test_the_targets_rules_see_the_die_the_attacker_added() -> None:
    """The attacker's board hears the adjudication first, so its d4 makes 14 into 15, a hit, by
    the time the target's rule decides. The rule raises the armor class to 20, and 15 misses."""
    fight, log = base.test.building.new_fight((9, 1))
    attacker, target = fight.initiative
    attacker.add_subscription(AddsToOwnAttack(attacker))
    raises = RaisesArmorClassAgainstAHit(target)
    target.add_subscription(raises)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert raises.added == [5]
    assert log.kind_names()[-1] == "Miss"


def test_a_rule_that_raises_armor_class_settles_the_attack_once() -> None:
    """The armor class is raised during the adjudication, so the one outcome published is the
    miss against armor class 20."""
    fight, log = base.test.building.new_fight((12,))
    attacker, target = fight.initiative
    target.add_subscription(RaisesArmorClassAgainstAHit(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.MISS_EVENTS
    miss = log.publications()[-1].event
    assert isinstance(miss, base.lib.event_kinds.Miss)
    # 12 + 5 = 17 against armor class 15 + 5 = 20
    assert miss.potential_hit.outcome is base.lib.event_kinds.HitOutcome.MISS


def test_the_attackers_rule_gets_a_chance_at_the_rerolls_die() -> None:
    """The reroll's dice are the first 12 and a new 3, of which the lower is used, but the
    attacker's rule rolls 18 and makes both 18, as Lucky lets its user choose among all three
    dice. 18 + 5 hits again for 6 + 3."""
    fight, log = base.test.building.new_fight((12, 5, 3, 18, 6))
    attacker, target = fight.initiative
    target.add_subscription(AsksForARerollOnce(target))
    attacker.add_subscription(TakesTheHighestOfAnotherDie(attacker))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.HIT_EVENTS[:8] + REROLL_HIT_EVENTS
    assert target.hit_points.current == 20 - 9


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsFireToOwnDamage(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like a flame tongue: 1d6 fire added to the damage its owner deals. The damage's
    modifiers are gathered on the target's board, so it listens there."""

    target: base.lib.unit.Unit

    def start(self) -> None:
        self.listen(
            self.target.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers
        )

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> bool:
        """Add the fire part to damage the owner deals, and go on listening."""
        if event.source is self.owner:
            event.parts.append(base.lib.damage.DamagePart("fire", 1, 6, 0))
        return True


def test_a_part_added_to_the_damage_is_rolled_and_counted() -> None:
    """12 + 5 hits; the longsword's 6 + 3 slashing and the added 4 fire make 13."""
    fight, _ = base.test.building.new_fight((12, 6, 4))
    attacker, target = fight.initiative
    attacker.add_subscription(AddsFireToOwnDamage(attacker, target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 13


# An event log entry as base.test.building.describe_entry gives it
type Entry = tuple[str, str, int, str, str]

# Piercing 1d8 + 3 and fire 2d6, with +5 to hit
FLAME_TONGUE_RAPIER = base.lib.attacks.ToHitAttack(
    "flame tongue rapier",
    True,
    5,
    [
        base.lib.damage.DamagePart("piercing", 1, 8, 3),
        base.lib.damage.DamagePart("fire", 2, 6, 0),
    ],
)


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsSneakAttack(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A stand-in for a level 5 rogue's Sneak Attack: 3d6 of the weapon's piercing added to the
    damage its owner deals. The real one adds its dice in the attacker's code once a hit is
    confirmed; this one adds them while the damage's modifiers are gathered on the target's
    board."""

    target: base.lib.unit.Unit

    def start(self) -> None:
        self.listen(
            self.target.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers
        )

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> bool:
        """Add the Sneak Attack dice to damage the owner deals, and go on listening."""
        if event.source is self.owner:
            event.parts.append(base.lib.damage.DamagePart("piercing", 3, 6, 0))
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class HalvesTheWholeHit(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rule like Uncanny Dodge: it halves the whole of an attack's damage to its owner, after
    resistance."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> bool:
        """Halve an attack's damage to the owner, and go on listening."""
        is_attack = isinstance(event.cause, base.lib.event_kinds.PotentialHit)
        if is_attack and event.target is self.owner:
            event.whole_hit_changes.append(base.lib.damage.Multiply("halved", 0.5))
        return True


def sneak_attack_with_flame_tongue_rapier(
    target_defenses: base.lib.damage.Defenses,
    halved: bool,
) -> tuple[base.lib.unit.Unit, list[Entry], list[str]]:
    """A rogue hits a 40 hit point target with a flame tongue rapier and Sneak Attack. Its dice
    roll 12 to hit, then 5 for the rapier's d8, 4 and 3 for the fire, and 6, 2 and 1 for Sneak
    Attack. Returns the target, the log's entries for the attack as describe_entry gives them,
    and the values of each event the attack published or a listener heard, as event_values gives
    them.

    Arguments:
        target_defenses: the damage types the target resists, is vulnerable to or is immune to.
        halved: whether the target has a rule that halves the whole hit (HalvesTheWholeHit).
    """
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    rogue = base.test.building.new_unit(core, "rogue", (12, 5, 4, 3, 6, 2, 1))
    target = base.test.building.new_unit(core, "target", (), 40, target_defenses)
    fight = base.lib.fight.Fight(
        core, base.test.building.BOOK_RULES, [rogue, target], base.test.building.new_room(core)
    )
    rogue.add_subscription(AddsSneakAttack(rogue, target))
    if halved:
        target.add_subscription(HalvesTheWholeHit(target))
    before_the_attack = len(log.entries)
    rogue.attack(fight, target, FLAME_TONGUE_RAPIER)
    attack_entries = log.entries[before_the_attack:]
    values = [
        event_values(entry.event)
        for entry in attack_entries
        if isinstance(entry, (base.lib.event_log.Publication, base.lib.event_log.Hearing))
    ]
    return target, [base.test.building.describe_entry(entry) for entry in attack_entries], values


def source_names(
    sources: collections.abc.Sequence[base.lib.events.Subscription[base.lib.events.Subscriber]],
) -> list[str]:
    """The kinds of subscription that gave a roll advantage or disadvantage, for a test to read."""
    return [type(source).__name__ for source in sources]


def event_values(event: base.lib.events.Event) -> str:
    """The values an attack's event carries, written out for a test to compare. Units are given by
    name."""
    match event:
        case base.lib.event_kinds.AttackModifiers():
            result = (
                f"{event.attacker.stats.name} attacks {event.target.stats.name} with "
                f"{event.to_hit_attack.name}: bonus {sum(event.roll.bonuses)}, advantage "
                f"{source_names(event.roll.advantage)}, disadvantage "
                f"{source_names(event.roll.disadvantage)}"
            )
        case base.lib.event_kinds.DefenseModifiers():
            result = f"defense: armor class bonuses {event.armor_class_bonuses}"
        case base.lib.event_kinds.AttackAdjudication():
            result = (
                f"die {event.die}, bonus {event.roll.bonus()}, added {event.added}, armor class "
                f"{event.armor_class}, armor class bonuses {event.armor_class_bonuses}"
            )
        case base.lib.event_kinds.AttackCheckOrSave():
            result = f"{event.roller.stats.name} rolls {event.dice}"
        case base.lib.event_kinds.PotentialHit():
            result = f"die {event.die}, {event.outcome.name}, critical {event.is_critical()}"
        case base.lib.event_kinds.DamageModifiers():
            parts = ", ".join(
                f"{part.dice_count}d{part.dice_sides} + {part.flat} {part.damage_type}"
                for part in event.parts
            )
            whole_hit = [change.reason for change in event.whole_hit_changes]
            result = f"critical {event.critical}: {parts}; whole hit changes {whole_hit}"
        case base.lib.event_kinds.Damage():
            by_type = ", ".join(
                f"{amount} {damage_type}" for damage_type, amount in event.settled.by_type.items()
            )
            result = (
                f"{event.source.stats.name} to {event.target.stats.name}, caused by "
                f"{type(event.cause).__name__}: {by_type}; total {event.settled.total}"
            )
        case _:
            result = type(event).__name__
    return result


# The log entries every flame tongue rapier hit starts with: the attack's events, then the
# damage's modifiers, which Sneak Attack hears and goes on listening for
RAPIER_HIT_ENTRIES: list[Entry] = [
    ("Publication", "unit:rogue-1", 1, "", "AttackModifiers"),
    ("Publication", "unit:target-1", 1, "", "DefenseModifiers"),
    ("Publication", "unit:rogue-1", 1, "", "AttackCheckOrSave"),
    ("Publication", "unit:target-1", 1, "", "AttackCheckOrSave"),
    ("Publication", "unit:rogue-1", 1, "", "AttackAdjudication"),
    ("Publication", "unit:target-1", 1, "", "AttackAdjudication"),
    ("Publication", "unit:rogue-1", 1, "", "PotentialHit"),
    ("Publication", "unit:target-1", 1, "", "PotentialHit"),
    ("Publication", "unit:target-1", 1, "", "DamageModifiers"),
    ("Hearing", "unit:target-1", 1, "AddsSneakAttack", "DamageModifiers, goes on"),
]

# The values of the events every flame tongue rapier hit starts with: a 12 on the die, plus 5,
# against armor class 15
RAPIER_HIT_VALUES = [
    "rogue attacks target with flame tongue rapier: bonus 5, advantage [], disadvantage []",
    "defense: armor class bonuses []",
    "rogue rolls [12]",
    "rogue rolls [12]",
    "die 12, bonus 5, added [], armor class 15, armor class bonuses []",
    "die 12, bonus 5, added [], armor class 15, armor class bonuses []",
    "die 12, HIT, critical False",
    "die 12, HIT, critical False",
]


def test_a_flame_tongue_rapier_with_sneak_attack_publishes_each_type_and_the_total() -> None:
    """The rapier's 5 + 3 and Sneak Attack's 6 + 2 + 1 are one piercing amount, 17; the fire is
    4 + 3 = 7; the total is 24. The log shows each event on its board, and what each carried."""
    target, entries, values = sneak_attack_with_flame_tongue_rapier(
        base.test.building.NO_DEFENSES, False
    )
    assert target.hit_points.current == 40 - 24
    assert entries == RAPIER_HIT_ENTRIES + [
        ("Publication", "unit:target-1", 1, "", "Damage"),
    ]
    # The log copies each event as it's published, then as each listener leaves it
    assert values == RAPIER_HIT_VALUES + [
        "critical False: 1d8 + 3 piercing, 2d6 + 0 fire; whole hit changes []",
        "critical False: 1d8 + 3 piercing, 2d6 + 0 fire, 3d6 + 0 piercing; whole hit changes []",
        "rogue to target, caused by PotentialHit: 17 piercing, 7 fire; total 24",
    ]


def test_resistance_halves_one_type_and_a_whole_hit_rule_the_sum() -> None:
    """The target resists fire and has a rule like Uncanny Dodge. Its fire 7 is halved on its
    own to 3 1/2, the piercing stays 17, and the rule halves the sum, 20 1/2, to 10 1/4, rounded
    down once at the end to 10."""
    resists_fire = base.lib.damage.Defenses(frozenset({"fire"}), frozenset(), frozenset())
    target, entries, values = sneak_attack_with_flame_tongue_rapier(resists_fire, True)
    assert target.hit_points.current == 40 - 10
    # Sneak Attack and the target's rule both hear the damage's modifiers on the target's board,
    # in an order the core doesn't promise, so the two hearings are compared as a set
    before_hearings = len(RAPIER_HIT_ENTRIES) - 1
    assert entries[:before_hearings] == RAPIER_HIT_ENTRIES[:before_hearings]
    assert set(entries[before_hearings:before_hearings + 2]) == {
        ("Hearing", "unit:target-1", 1, "AddsSneakAttack", "DamageModifiers, goes on"),
        ("Hearing", "unit:target-1", 1, "HalvesTheWholeHit", "DamageModifiers, goes on"),
    }
    assert entries[before_hearings + 2:] == [("Publication", "unit:target-1", 1, "", "Damage")]
    # The log copies each event as it's published, then as each listener leaves it. The copy
    # after the first hearing has Sneak Attack's dice or the halving, whichever came first; the
    # copy after both has both
    published = len(RAPIER_HIT_VALUES) + 1
    assert values[:published] == RAPIER_HIT_VALUES + [
        "critical False: 1d8 + 3 piercing, 2d6 + 0 fire; whole hit changes []",
    ]
    assert values[published] in {
        "critical False: 1d8 + 3 piercing, 2d6 + 0 fire, 3d6 + 0 piercing; whole hit changes []",
        "critical False: 1d8 + 3 piercing, 2d6 + 0 fire; whole hit changes ['halved']",
    }
    assert values[published + 1:] == [
        "critical False: 1d8 + 3 piercing, 2d6 + 0 fire, 3d6 + 0 piercing; "
        "whole hit changes ['halved']",
        "rogue to target, caused by PotentialHit: 17 piercing, 7/2 fire; total 10",
    ]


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
    """A rule like Legendary Resistance: when a saving throw fails, the unit succeeds instead.
    It sets success on every throw, which changes nothing on one that already succeeds."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.SavingThrow, self.saving_throw)

    def saving_throw(self, event: base.lib.event_kinds.SavingThrow) -> bool:
        """Turn a failure into a success, and go on listening."""
        event.success = True
        return True


def test_a_saving_throw_goes_through_modifiers_dice_adjudication_and_outcome() -> None:
    """9 + 2 = 11 fails dc 12."""
    fight, log = base.test.building.new_fight((), (9,))
    _, target = fight.initiative
    saving_throw = target.saving_throw("dexterity", 12)
    assert log.kind_names() == [
        "SavingThrowModifiers",
        "AttackCheckOrSave",
        "SavingThrowAdjudication",
        "SavingThrow",
    ]
    assert not saving_throw.success


def test_a_rule_can_change_a_saving_throws_dice() -> None:
    """The rule rolls 15 after the 9, and 15 + 2 = 17 succeeds against dc 12."""
    fight, _ = base.test.building.new_fight((), (9, 15))
    _, target = fight.initiative
    target.add_subscription(TakesTheHighestOfAnotherDie(target))
    saving_throw = target.saving_throw("dexterity", 12)
    assert saving_throw.total == 17
    assert saving_throw.success


def test_a_die_added_before_the_outcome_counts_in_the_result() -> None:
    """9 + 2 = 11 falls short of dc 12; the d4 of 1, added after seeing the die, makes it 12."""
    fight, _ = base.test.building.new_fight((), (9, 1))
    _, target = fight.initiative
    target.add_subscription(AddsAfterSeeing(target))
    saving_throw = target.saving_throw("dexterity", 12)
    assert saving_throw.success
    assert saving_throw.total == 12


def test_a_rule_can_turn_a_failed_saving_throw_into_a_success() -> None:
    """The failure is published once, as the log's copy shows, and Legendary Resistance makes it
    a success."""
    fight, log = base.test.building.new_fight((), (9,))
    _, target = fight.initiative
    target.add_subscription(SucceedsInstead(target))
    saving_throw = target.saving_throw("dexterity", 12)
    published = log.publications()[-1].event
    assert isinstance(published, base.lib.event_kinds.SavingThrow)
    assert not published.success
    assert saving_throw.success
