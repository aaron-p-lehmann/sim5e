"""The kinds of event the core publishes so far (base/docs/design/events.md, section 3).

Each is a frozen dataclass carrying what the design says the event carries: no event changes
once it's made. Rules gather into an event's lists instead (Shield's armor class bonus goes in
AttackAdjudication.armor_class_bonuses, Uncanny Dodge's change in
DamageModifiers.whole_hit_changes), and the next event is built from what was gathered.

A d20 roll comes in three events: its modifiers, gathered before the roll; its adjudication,
which gathers the changes made after the die is seen but before the outcome is settled (a Bardic
Inspiration die, Shield's armor class); and its outcome, settled once. A rule that turns a failed
saving throw into a success (Legendary Resistance) adds itself to the outcome's
successes_instead.
"""

import dataclasses
import typing

import base.lib.attacks
import base.lib.damage
import base.lib.dice
import base.lib.events

# unit.py imports this module to make its events, so importing unit here at run time would be a
# cycle. The events only name units in type hints, so mypy alone needs the import.
if typing.TYPE_CHECKING:
    import base.lib.unit


@dataclasses.dataclass(frozen=True)
class TurnStart(base.lib.events.Event):
    """A unit's turn starts. Published by the fight, on the unit's board."""

    unit: base.lib.unit.Unit


@dataclasses.dataclass(frozen=True)
class AttackModifiers(base.lib.events.Event):
    """The attack side's modifiers are gathered, before the die is rolled. On the attacker's
    board only, where its rules (Bless, Pack Tactics) add to roll."""

    attacker: base.lib.unit.Unit
    target: base.lib.unit.Unit
    to_hit_attack: base.lib.attacks.ToHitAttack
    rules: base.lib.attacks.AttackRules
    roll: base.lib.dice.RollGathering


@dataclasses.dataclass(frozen=True)
class DefenseModifiers(base.lib.events.Event):
    """The defense side's modifiers are gathered, after the attack side's and before the die is
    rolled. On the target's board only. Rules add to armor_class_bonuses (cover) and to the
    attack's roll (Dodge's disadvantage)."""

    attack: AttackModifiers
    armor_class_bonuses: list[int]


@dataclasses.dataclass(frozen=True)
class AttackAdjudication(base.lib.events.Event):
    """The attack's d20 has been rolled and the outcome is being worked out. On the attacker's
    board, then the target's, so a die the attacker adds is in before the target's rules decide.
    armor_class starts as the target's with the defense's bonuses from before the roll. Rules add
    to added (a die rolled after seeing the d20, like Bardic Inspiration) and to
    armor_class_bonuses (Shield). A rule on the target's side checks that its owner is the
    target, since the attacker's board hears this too."""

    modifiers: AttackModifiers
    defense: DefenseModifiers
    die: int
    roll: base.lib.dice.RollModifiers
    armor_class: int
    added: list[int]
    armor_class_bonuses: list[int]

    def total(self) -> int:
        """The die, the bonuses gathered before the roll, and what was added after it."""
        return self.die + self.roll.bonus() + sum(self.added)

    def total_armor_class(self) -> int:
        """The target's armor class with every bonus added so far."""
        return self.armor_class + sum(self.armor_class_bonuses)

    def margin(self) -> int:
        """The attack side, the total, minus the defense side, the armor class with its bonuses.
        Above 0 hits, below 0 misses, and 0 is a tie."""
        return self.total() - self.total_armor_class()

    def is_hit(self) -> bool:
        """True if the attack hits as things stand now."""
        return self.modifiers.rules.hits(self.die, self.margin())


@dataclasses.dataclass(frozen=True)
class CriticalHit(base.lib.events.Event):
    """The attack's d20 came up in the critical range. On the attacker's board. The attack hits
    with no adjudication. A rule that says this one isn't a critical hit after all, such as a
    campaign's confirming roll, puts itself in unconfirmed, and the damage is a plain hit's. Rules
    that add to a critical hit (Savage Attacks, Brutal Critical) listen here too.

    Fields:
        modifiers: the attack's modifiers, as gathered on the attacker's board.
        defense: the defense's modifiers, as gathered on the target's board.
        roll: the roll's modifiers, fixed: the bonuses and what gave advantage or disadvantage.
        die: the d20 as it came up.
        unconfirmed: the rules that say it isn't a critical hit.
    """

    modifiers: AttackModifiers
    defense: DefenseModifiers
    roll: base.lib.dice.RollModifiers
    die: int
    unconfirmed: list[base.lib.events.Subscription[base.lib.events.Subscriber]]

    def is_confirmed(self) -> bool:
        """True if no rule said it isn't a critical hit."""
        return not self.unconfirmed


@dataclasses.dataclass(frozen=True)
class Fumble(base.lib.events.Event):
    """The attack's d20 came up 1. On the attacker's board. The attack misses with no
    adjudication. By the book nothing more happens; a campaign with critical fumbles listens here.

    Fields:
        modifiers: the attack's modifiers, as gathered on the attacker's board.
        defense: the defense's modifiers, as gathered on the target's board.
        roll: the roll's modifiers, fixed, so a rule can roll again with the same ones.
    """

    modifiers: AttackModifiers
    defense: DefenseModifiers
    roll: base.lib.dice.RollModifiers


@dataclasses.dataclass(frozen=True)
class Attack(base.lib.events.Event):
    """An attack's outcome, settled once: by the die (a critical hit or a 1), or from the
    adjudication.
    On the target's board. After it, the attacker deals the damage or publishes Miss.

    Fields:
        modifiers: the attack's modifiers, as gathered on the attacker's board.
        defense: the defense's modifiers, as gathered on the target's board.
        roll: the roll's modifiers, fixed.
        die: the d20 as it came up.
        hits: whether it hit.
        critical: whether it was a critical hit.
    """

    modifiers: AttackModifiers
    defense: DefenseModifiers
    roll: base.lib.dice.RollModifiers
    die: int
    hits: bool
    critical: bool


@dataclasses.dataclass(frozen=True)
class Miss(base.lib.events.Event):
    """An attack missed. On the attacker's board, then the target's: the attacker's rules (a
    campaign's fumble) and the target's (Riposte) both respond here, each checking whose side its
    owner is on. A hit has no event of its own: rules that care hear its damage, whose cause is
    the attack."""

    attack: Attack


@dataclasses.dataclass(frozen=True)
class DamageModifiers(base.lib.events.Event):
    """Damage's modifiers are gathered, before any die is rolled. On the target's board. Rules add
    parts (Sneak Attack's dice), changes to one type (Heavy Armor Master) and changes to the whole
    hit (Uncanny Dodge); once it's published they're fixed in a DamageChangeCollection."""

    source: base.lib.unit.Unit
    target: base.lib.unit.Unit
    cause: base.lib.events.Event
    critical: bool
    parts: list[base.lib.damage.DamagePart]
    per_type_changes: dict[str, list[base.lib.damage.DamageChange]]
    whole_hit_changes: list[base.lib.damage.DamageChange]


@dataclasses.dataclass(frozen=True)
class Damage(base.lib.events.Event):
    """Damage has been dealt and taken off the target. On the target's board."""

    source: base.lib.unit.Unit
    target: base.lib.unit.Unit
    cause: base.lib.events.Event
    settled: base.lib.damage.SettledDamage

    def total(self) -> int:
        """All the damage dealt, every type together, rounded down once."""
        return self.settled.total


@dataclasses.dataclass(frozen=True)
class SavingThrowModifiers(base.lib.events.Event):
    """A saving throw's modifiers are gathered, before the die is rolled. On the unit's board.
    roll starts with the unit's saving throw bonus for the ability."""

    unit: base.lib.unit.Unit
    ability: str
    dc: int
    roll: base.lib.dice.RollGathering


@dataclasses.dataclass(frozen=True)
class SavingThrowAdjudication(base.lib.events.Event):
    """The saving throw's d20 has been rolled and the outcome is being worked out. On the unit's
    board. Rules that act after seeing the die but before the outcome add a die they rolled to
    added."""

    modifiers: SavingThrowModifiers
    die: int
    roll: base.lib.dice.RollModifiers
    added: list[int]

    def total(self) -> int:
        """The die, the bonuses gathered before the roll, and what was added after it."""
        return self.die + self.roll.bonus() + sum(self.added)


@dataclasses.dataclass(frozen=True)
class SavingThrow(base.lib.events.Event):
    """A saving throw's outcome as rolled. On the unit's board. A rule that turns a failure into a
    success (Legendary Resistance) adds its name to successes_instead, and is_success() gives the
    outcome that stands."""

    adjudication: SavingThrowAdjudication
    total: int
    roll_succeeded: bool
    successes_instead: list[str]

    def is_success(self) -> bool:
        """True if the roll succeeded, or a rule made it a success."""
        return self.roll_succeeded or bool(self.successes_instead)


@dataclasses.dataclass(frozen=True)
class ConcentrationStart(base.lib.events.Event):
    """A caster started concentrating on a spell, which ends any other spell it was concentrating
    on. Published by the spell's effect, on the caster's board."""

    caster: base.lib.unit.Unit
    spell: str


@dataclasses.dataclass(frozen=True)
class ConcentrationEnd(base.lib.events.Event):
    """A caster's concentration ended. Published by the spell's effect, on the caster's board."""

    caster: base.lib.unit.Unit
    spell: str
    reason: str


@dataclasses.dataclass(frozen=True)
class ShortRest(base.lib.events.Event):
    """A unit finished a short rest. On its own board, since every creature rests on its own.
    Published by the unit's resting effect once the rest is long enough; uses that come back on a
    short rest recover here, and hit dice are spent.

    Fields:
        unit: who rested.
    """

    unit: base.lib.unit.Unit


@dataclasses.dataclass(frozen=True)
class LongRest(base.lib.events.Event):
    """A unit finished a long rest. On its own board, since every creature rests on its own (one
    can finish a long rest while another's is interrupted). Published by the unit's resting effect
    once the rest is long enough; uses that come back on a long rest (Lucky's luck points)
    recover here.

    Fields:
        unit: who rested.
    """

    unit: base.lib.unit.Unit


@dataclasses.dataclass(frozen=True)
class TimePasses(base.lib.events.Event):
    """Time moved on. Published by the Clock, on its board.

    Fields:
        seconds: how long passed.
        now: the time it is now, in seconds since the clock's start.
    """

    seconds: int
    now: int


@dataclasses.dataclass(frozen=True)
class Dawn(base.lib.events.Event):
    """A new day starts. Published by the Clock, on its board, at the time of day its dawn is set
    to. Uses that come back "at dawn" (many magic items) recover here.

    Fields:
        now: the time it is, in seconds since the clock's start.
    """

    now: int


@dataclasses.dataclass(frozen=True)
class UnexpectedEventCheck(base.lib.events.Event):
    """Time to roll for something unexpected. Published by the Clock, on its board, once each
    short rest's length, day and night. The Room rolls on its area's table, and a unit with its
    own chance of turning up rolls that. A watch has no event of its own: it's a stretch of these
    checks, which a rest hands out to the characters on watch.

    Fields:
        now: the time it is, in seconds since the clock's start.
    """

    now: int
