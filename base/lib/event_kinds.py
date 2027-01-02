"""The kinds of event the core publishes so far (base/docs/design/events.md, section 3).

Each is a dataclass carrying what the design says the event carries. One that only says what
happened is frozen. Rules gather several contributions into an event's lists (Shield's armor class
bonus goes in AttackAdjudication.armor_class_bonuses, Uncanny Dodge's change in
DamageModifiers.whole_hit_changes), and the next event is built from what was gathered. An event
that carries one result rules can set is slotted and changeable instead (PotentialHit.reroll).

A d20 roll comes in four events: its modifiers, gathered before the roll; its dice, which rules
like Lucky can change before one is chosen (AttackCheckOrSave); its adjudication, which gathers
the changes made after the die is seen but before the outcome is settled (a Bardic Inspiration
die, Shield's armor class); and its outcome. A die of 1 or in the critical range settles an
attack's outcome with no adjudication. A rule that turns a failed saving throw into a success
(Legendary Resistance) sets the outcome's success.
"""

import dataclasses
import enum
import typing

import base.lib.attacks
import base.lib.damage
import base.lib.dice
import base.lib.events

# unit.py imports this module to make its events, so importing unit here at run time would be a
# cycle. The events only name units in type hints, so mypy alone needs the import.
if typing.TYPE_CHECKING:
    import base.lib.room
    import base.lib.unit


@dataclasses.dataclass(frozen=True)
class TurnStart(base.lib.events.Event):
    """A unit's turn starts. Published by the fight, on the unit's board."""

    unit: base.lib.unit.Unit


@dataclasses.dataclass(frozen=True)
class LeavingCube(base.lib.events.Event):
    """A unit is about to step from one cube to the next, and is still in the first. Published by
    the mover, on its own board and on the boards of the units threatening the cubes it's
    leaving. Rules that act before the mover leaves listen here: an opportunity attack, "right
    before the creature leaves your reach".

    Fields:
        mover: who steps.
        start: the corner of its box now.
        end: the corner of its box after the step.
        willing: whether it chose to move. Forced movement doesn't provoke opportunity attacks.
    """

    mover: base.lib.unit.Unit
    start: base.lib.room.Cube
    end: base.lib.room.Cube
    willing: bool


@dataclasses.dataclass(frozen=True)
class EnteringCube(base.lib.events.Event):
    """A unit has stepped from one cube to the next, and is in it now. Published by the mover, on
    the room's board. Rules about where the mover now is listen here: a hidden trap, an area's
    edge.

    Fields:
        mover: who stepped.
        start: the corner of its box before the step.
        end: the corner of its box now.
        willing: whether it chose to move.
    """

    mover: base.lib.unit.Unit
    start: base.lib.room.Cube
    end: base.lib.room.Cube
    willing: bool


@dataclasses.dataclass(frozen=True)
class Move(base.lib.events.Event):
    """A unit's move has ended. Published by the mover, or by the Room when it drops a unit that
    falls, on the room's board. The Room works out the mover's threatened cubes again here, and
    rules about where a move ended listen here.

    Fields:
        mover: who moved.
        walked: the corners of its box it stepped to, in order, ending where it landed if it
            fell.
        willing: whether it chose to move.
    """

    mover: base.lib.unit.Unit
    walked: tuple[base.lib.room.Cube, ...]
    willing: bool


@dataclasses.dataclass(frozen=True)
class Fall(base.lib.events.Event):
    """A unit with nothing under it falls. Published by the Room, on its board, before the unit
    lands and takes its falling damage. The damage's cause is this event, so a rule that changes
    falling damage (Slow Fall, feather fall) listens for the faller's DamageModifiers and checks
    for a Fall there.

    Fields:
        unit: who falls.
        feet: how far it falls, which the damage is worked out from.
    """

    unit: base.lib.unit.Unit
    feet: int


@dataclasses.dataclass(slots=True)
class AttackModifiers(base.lib.events.Event):
    """The attack side's modifiers are gathered, before the die is rolled. On the attacker's
    board only, where its rules (Bless, Pack Tactics) add to roll, and rules that widen the
    critical range (Improved Critical) lower critical_from.

    Fields:
        attacker: who attacks.
        target: who is attacked.
        to_hit_attack: what the attack is made with, so a rule can see whether it's one it
            covers (Improved Critical covers weapon attacks).
        rules: the fight's attack rules.
        roll: the roll's modifiers being gathered.
        critical_from: the lowest die that is a critical hit. It starts at the book's 20; a
            rule lowers it to its own number only if that's lower, so ranges don't stack.
    """

    attacker: base.lib.unit.Unit
    target: base.lib.unit.Unit
    to_hit_attack: base.lib.attacks.ToHitAttack
    rules: base.lib.attacks.AttackRules
    roll: base.lib.dice.RollGathering
    critical_from: int


@dataclasses.dataclass(frozen=True)
class DefenseModifiers(base.lib.events.Event):
    """The defense side's modifiers are gathered, after the attack side's and before the die is
    rolled. On the target's board only. Rules add to armor_class_bonuses (cover) and to the
    attack's roll (Dodge's disadvantage)."""

    attack: AttackModifiers
    armor_class_bonuses: list[int]


@dataclasses.dataclass(slots=True)
class AttackCheckOrSave(base.lib.events.Event):
    """A d20 roll's dice are rolled, before anything is settled from them: an attack roll, an
    ability check or a saving throw. On the roller's board, with every die rolled, so the
    roller's rules (Lucky) can change them before the roller chooses one. For an attack roll,
    then the same event on the target's board too, with the one die the attacker chose, so the
    target's rules (Lucky) can change it before the attack is settled. A rule changes dice, and
    the roller reads them after the publication and sets them anew before the next.

    Fields:
        roller: who rolls. A rule checks it to tell its owner's own rolls from attacks against
            its owner.
        kind: what the d20 is rolled for.
        roll: the roll's modifiers, fixed, so a rule can see advantage and disadvantage.
        dice: the d20s as they came up. On the roller's board, the one or two dice rolled; on
            the target's board, the one die the attacker chose. For a reroll, the first die and
            the new one on the roller's board, of which the lower is used. The roller chooses
            among them once the publication is over: as advantage and disadvantage say on its
            own board, and the lowest on the target's.
    """

    roller: base.lib.unit.Unit
    kind: base.lib.dice.D20RollKind
    roll: base.lib.dice.RollModifiers
    dice: list[int]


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
        return self.margin() >= self.modifiers.rules.hit_margin


class HitOutcome(enum.Enum):
    """How an attack roll came out: by the die (a 1 misses, a die in the critical range is a
    critical hit) or by the adjudication."""

    MISS = enum.auto()
    HIT = enum.auto()
    CRITICAL_HIT = enum.auto()


@dataclasses.dataclass(slots=True)
class PotentialHit(base.lib.events.Event):
    """An attack roll hit, before its damage. On the attacker's board, then the target's: the
    attacker's rules (a campaign's confirming roll, a vorpal sword) act first, and the target's
    (Silvery Barbs, adamantine armor) see what they did. A miss is never published this way: the
    attacker publishes Miss with it instead.

    A rule that makes the attacker roll the d20 again and use the lower die (Silvery Barbs) sets
    reroll; the attacker then settles a new PotentialHit from the lower die, with the same
    modifiers, and publishes that. A rule that makes a critical hit a plain hit (a campaign's
    confirming roll that misses, adamantine armor) changes outcome to HIT.

    Fields:
        modifiers: the attack's modifiers, as gathered on the attacker's board.
        defense: the defense's modifiers, as gathered on the target's board.
        roll: the roll's modifiers, fixed, so a rule can roll again with the same ones.
        die: the d20 the outcome was settled from.
        outcome: how the roll came out, as the die settled it and as rules have changed it
            since.
        reroll: whether a rule makes the attacker roll again. False when it's made.
    """

    modifiers: AttackModifiers
    defense: DefenseModifiers
    roll: base.lib.dice.RollModifiers
    die: int
    outcome: HitOutcome
    reroll: bool = False

    def is_hit(self) -> bool:
        """True if the roll hit, critically or not."""
        return self.outcome is not HitOutcome.MISS

    def is_critical(self) -> bool:
        """True if the roll is a critical hit."""
        return self.outcome is HitOutcome.CRITICAL_HIT


@dataclasses.dataclass(frozen=True)
class Miss(base.lib.events.Event):
    """An attack missed. On the attacker's board, then the target's: the attacker's rules and the
    target's (Riposte) both respond here, each checking whose side its owner is on. A hit has no
    event of its own beyond PotentialHit: rules that care about its damage hear the damage, whose
    cause is the PotentialHit.

    Fields:
        potential_hit: the roll's outcome, a miss.
    """

    potential_hit: PotentialHit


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


@dataclasses.dataclass(slots=True)
class SavingThrow(base.lib.events.Event):
    """A saving throw's outcome. On the unit's board. A rule that turns a failure into a success
    (Legendary Resistance) sets success.

    Fields:
        adjudication: the throw's adjudication, with its die and what was added.
        total: the throw's total.
        success: whether the throw succeeds: as rolled when it's made, and as rules have set it
            since.
    """

    adjudication: SavingThrowAdjudication
    total: int
    success: bool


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
