"""The kinds of event the prototype publishes, as listed in base/docs/design/events.md, section 3.

Each is a frozen dataclass carrying what the design says the event carries: no event changes
once it's made. Rules gather into an event's lists instead (Shield's armor class bonus goes in
AttackModifiers.armor_class_bonuses, Uncanny Dodge's change in DamageModifiers.changes), and the
next event is built from what was gathered.

A d20 roll comes in three events: its modifiers, gathered before the roll; the roll, which
gathers the changes made after the die is seen but before the outcome (a Bardic Inspiration
die); and the result. A rule that acts on the outcome (Shield on a hit, Legendary Resistance on a
failure) has the roller publish a replacement result, and the newest result stands.
"""

from __future__ import annotations

import dataclasses
import typing

import base.lib.attacks
import base.lib.damage
import base.lib.dice
import base.lib.events

if typing.TYPE_CHECKING:
    import base.lib.controller
    import base.lib.unit


@dataclasses.dataclass(frozen=True)
class TurnStart(base.lib.events.Event):
    """A unit's turn starts. Published by the fight, on the unit's board."""

    unit: base.lib.unit.Unit

    def decider(self) -> base.lib.controller.Controller:
        return self.unit.controller


@dataclasses.dataclass(frozen=True)
class AttackModifiers(base.lib.events.Event):
    """An attack's modifiers are gathered, before the die is rolled. On the target's board.
    roll starts with the weapon's attack bonus; armor_class is the target's own, and rules add
    to armor_class_bonuses."""

    attacker: base.lib.unit.Unit
    target: base.lib.unit.Unit
    weapon: base.lib.attacks.Weapon
    rules: base.lib.attacks.AttackRules
    roll: base.lib.dice.RollModifiers
    armor_class: int
    armor_class_bonuses: list[int]

    def decider(self) -> base.lib.controller.Controller:
        return self.target.controller


@dataclasses.dataclass(frozen=True)
class AttackRoll(base.lib.events.Event):
    """The attack's d20 has been rolled, with what was gathered added: bonus to the die, and
    armor_class to beat. On the target's board. Rules that act after seeing the die but before
    the outcome add dice to added_dice. results holds the attack's results, newest last."""

    modifiers: AttackModifiers
    die: int
    bonus: int
    armor_class: int
    added_dice: list[int]
    results: list[Attack]

    def decider(self) -> base.lib.controller.Controller:
        return self.modifiers.target.controller


@dataclasses.dataclass(frozen=True)
class Attack(base.lib.events.Event):
    """An attack's result: whether it hits, with the total and armor class it was settled on.
    On the target's board. A rule that acts on a hit (Shield) has the attacker publish a
    replacement, and the newest result is the one that stands; after it, the attacker deals the
    damage or publishes Miss. reason names the rule that made a replacement, or is empty."""

    roll: AttackRoll
    total: int
    armor_class: int
    hits: bool
    reason: str

    def decider(self) -> base.lib.controller.Controller:
        return self.roll.modifiers.target.controller

    def hits_against(self, armor_class: int) -> bool:
        """True if this attack's die and total would hit this armor class."""
        return self.roll.modifiers.rules.hits(self.roll.die, self.total, armor_class)


@dataclasses.dataclass(frozen=True)
class Miss(base.lib.events.Event):
    """An attack missed. On the target's board. A fumble result, where a campaign has them, and
    Riposte respond here. A hit has no event of its own: rules that care hear its damage, whose
    cause is the attack."""

    attacker: base.lib.unit.Unit
    target: base.lib.unit.Unit
    weapon: base.lib.attacks.Weapon
    fumble: bool

    def decider(self) -> base.lib.controller.Controller:
        return self.target.controller


@dataclasses.dataclass(frozen=True)
class DamageModifiers(base.lib.events.Event):
    """Damage's modifiers are gathered, before any die is rolled. On the target's board."""

    source: base.lib.unit.Unit
    target: base.lib.unit.Unit
    cause: base.lib.events.Event
    critical: bool
    parts: list[base.lib.damage.DamagePart]
    changes: base.lib.damage.DamageChanges

    def decider(self) -> base.lib.controller.Controller:
        return self.target.controller


@dataclasses.dataclass(frozen=True)
class Damage(base.lib.events.Event):
    """Damage has been dealt and taken off the target. On the target's board."""

    source: base.lib.unit.Unit
    target: base.lib.unit.Unit
    cause: base.lib.events.Event
    settled: base.lib.damage.SettledDamage

    def decider(self) -> base.lib.controller.Controller:
        return self.target.controller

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
    roll: base.lib.dice.RollModifiers

    def decider(self) -> base.lib.controller.Controller:
        return self.unit.controller


@dataclasses.dataclass(frozen=True)
class SavingThrowRoll(base.lib.events.Event):
    """The saving throw's d20 has been rolled, with what was gathered added in bonus. On the
    unit's board. Rules that act after seeing the die but before the outcome add dice to
    added_dice. results holds the saving throw's results, newest last."""

    modifiers: SavingThrowModifiers
    die: int
    bonus: int
    added_dice: list[int]
    results: list[SavingThrow]

    def decider(self) -> base.lib.controller.Controller:
        return self.modifiers.unit.controller


@dataclasses.dataclass(frozen=True)
class SavingThrow(base.lib.events.Event):
    """A saving throw's result. On the unit's board. A rule that acts on a failure (Legendary
    Resistance) has the unit publish a replacement, and the newest result is the one that
    stands. reason names the rule that made a replacement, or is empty."""

    roll: SavingThrowRoll
    total: int
    succeeded: bool
    reason: str

    def decider(self) -> base.lib.controller.Controller:
        return self.roll.modifiers.unit.controller


@dataclasses.dataclass(frozen=True)
class ConcentrationStart(base.lib.events.Event):
    """A caster started concentrating on a spell, which ends any other spell it was concentrating
    on. Published by the spell's effect, on the caster's board."""

    caster: base.lib.unit.Unit
    spell: str

    def decider(self) -> base.lib.controller.Controller:
        return self.caster.controller


@dataclasses.dataclass(frozen=True)
class ConcentrationEnd(base.lib.events.Event):
    """A caster's concentration ended. Published by the spell's effect, on the caster's board."""

    caster: base.lib.unit.Unit
    spell: str
    reason: str

    def decider(self) -> base.lib.controller.Controller:
        return self.caster.controller
