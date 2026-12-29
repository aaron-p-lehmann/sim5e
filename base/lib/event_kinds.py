"""The kinds of event the prototype publishes, as listed in base/docs/design/events.md, section 3.

Each is a dataclass carrying what the design says the event carries. Rules that respond to an
event change its fields: an armor class bonus raises AttackModifiers.armor_class, Uncanny Dodge
adds a change to DamageModifiers.changes.
"""

from __future__ import annotations

import dataclasses
import typing

import base.lib.attacks
import base.lib.damage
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


@dataclasses.dataclass(slots=True)
class AttackModifiers(base.lib.events.Event):
    """An attack's modifiers are gathered, before the die is rolled. On the target's board.
    bonus_dice are the sizes of dice rolled and added to the d20, such as Bless's 4."""

    attacker: base.lib.unit.Unit
    target: base.lib.unit.Unit
    weapon: base.lib.attacks.Weapon
    attack_bonus: int
    armor_class: int
    advantage: list[str]
    disadvantage: list[str]
    bonus_dice: list[int]

    def decider(self) -> base.lib.controller.Controller:
        return self.target.controller


@dataclasses.dataclass(slots=True)
class Attack(base.lib.events.Event):
    """The attack's die has been rolled, and the result isn't final yet: Shield can still raise
    the armor class. On the target's board. After it, the attacker deals the damage or publishes
    Miss."""

    attacker: base.lib.unit.Unit
    target: base.lib.unit.Unit
    weapon: base.lib.attacks.Weapon
    die: int
    attack_bonus: int
    armor_class: int
    rules: base.lib.attacks.AttackRules

    def decider(self) -> base.lib.controller.Controller:
        return self.target.controller

    def total(self) -> int:
        """The die plus the attack bonus."""
        return self.die + self.attack_bonus

    def hits_against(self, armor_class: int) -> bool:
        """True if the attack, as it stands, would hit this armor class."""
        return self.rules.hits(self.die, self.total(), armor_class)

    def hits(self) -> bool:
        """True if the attack, as it stands, hits."""
        return self.hits_against(self.armor_class)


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


@dataclasses.dataclass(slots=True)
class SavingThrowModifiers(base.lib.events.Event):
    """A saving throw's modifiers are gathered, before the die is rolled. On the unit's board.
    bonus_dice are the sizes of dice rolled and added to the d20, such as Bless's 4."""

    unit: base.lib.unit.Unit
    ability: str
    dc: int
    bonus: int
    advantage: list[str]
    disadvantage: list[str]
    bonus_dice: list[int]

    def decider(self) -> base.lib.controller.Controller:
        return self.unit.controller


@dataclasses.dataclass(slots=True)
class SavingThrow(base.lib.events.Event):
    """A saving throw's die has been rolled, and the result isn't final yet (Legendary Resistance
    would step in here). On the unit's board."""

    unit: base.lib.unit.Unit
    ability: str
    dc: int
    die: int
    bonus: int

    def decider(self) -> base.lib.controller.Controller:
        return self.unit.controller

    def succeeded(self) -> bool:
        """True if the die plus the bonus meets the dc."""
        return self.die + self.bonus >= self.dc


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
