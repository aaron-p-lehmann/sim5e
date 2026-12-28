"""The kinds of event the prototype publishes, as listed in base/docs/design/events.md, section 3.

Each is a dataclass carrying what the design says the event carries. Rules that respond to an
event change its fields: an armor class bonus raises AttackModifiers.armor_class, Uncanny Dodge
adds a change to DamageModifiers.changes.
"""

import dataclasses
import fractions
import typing

import base.lib.attacks
import base.lib.damage
import base.lib.events

if typing.TYPE_CHECKING:
    import base.lib.controller
    import base.lib.unit


@dataclasses.dataclass(frozen=True)
class TurnStart(base.lib.events.Event):
    """A unit's turn starts. On the fight's board."""

    unit: "base.lib.unit.Unit"

    def decider(self) -> "base.lib.controller.Controller":
        return self.unit.controller


@dataclasses.dataclass(slots=True)
class AttackModifiers(base.lib.events.Event):
    """An attack's modifiers are gathered, before the die is rolled. On the fight's board."""

    attacker: "base.lib.unit.Unit"
    target: "base.lib.unit.Unit"
    weapon: base.lib.attacks.Weapon
    attack_bonus: int
    armor_class: int
    advantage: list[str]
    disadvantage: list[str]

    def decider(self) -> "base.lib.controller.Controller":
        return self.target.controller


@dataclasses.dataclass(slots=True)
class Attack(base.lib.events.Event):
    """The attack's die has been rolled, and the result isn't final yet: Shield can still raise
    the armor class. On the fight's board. After it, the attacker publishes Hit or Miss."""

    attacker: "base.lib.unit.Unit"
    target: "base.lib.unit.Unit"
    weapon: base.lib.attacks.Weapon
    die: int
    attack_bonus: int
    armor_class: int
    rules: base.lib.attacks.AttackRules

    def decider(self) -> "base.lib.controller.Controller":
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
class Hit(base.lib.events.Event):
    """An attack hit. On the fight's board. Riders respond here, and added damage (Sneak Attack)
    goes into damage, which the attacker then deals."""

    attacker: "base.lib.unit.Unit"
    target: "base.lib.unit.Unit"
    weapon: base.lib.attacks.Weapon
    critical: bool
    damage: list[base.lib.damage.DamagePart]

    def decider(self) -> "base.lib.controller.Controller":
        return self.target.controller


@dataclasses.dataclass(frozen=True)
class Miss(base.lib.events.Event):
    """An attack missed. On the fight's board. A fumble result, where a campaign has them, and
    Riposte respond here."""

    attacker: "base.lib.unit.Unit"
    target: "base.lib.unit.Unit"
    weapon: base.lib.attacks.Weapon
    fumble: bool

    def decider(self) -> "base.lib.controller.Controller":
        return self.target.controller


@dataclasses.dataclass(frozen=True)
class DamageModifiers(base.lib.events.Event):
    """Damage's modifiers are gathered, before any die is rolled. On the target's board."""

    source: "base.lib.unit.Unit"
    target: "base.lib.unit.Unit"
    cause: str
    critical: bool
    parts: list[base.lib.damage.DamagePart]
    changes: base.lib.damage.DamageChanges

    def decider(self) -> "base.lib.controller.Controller":
        return self.target.controller


@dataclasses.dataclass(frozen=True)
class Damage(base.lib.events.Event):
    """Damage has been dealt and taken off the target. On the target's board."""

    source: "base.lib.unit.Unit"
    target: "base.lib.unit.Unit"
    cause: str
    amounts: dict[str, fractions.Fraction]

    def decider(self) -> "base.lib.controller.Controller":
        return self.target.controller

    def total(self) -> int:
        """All the damage dealt, every type together, rounded down once."""
        return base.lib.damage.total(self.amounts)


@dataclasses.dataclass(slots=True)
class SavingThrowModifiers(base.lib.events.Event):
    """A saving throw's modifiers are gathered, before the die is rolled. On the unit's board."""

    unit: "base.lib.unit.Unit"
    ability: str
    dc: int
    bonus: int
    advantage: list[str]
    disadvantage: list[str]

    def decider(self) -> "base.lib.controller.Controller":
        return self.unit.controller


@dataclasses.dataclass(slots=True)
class SavingThrow(base.lib.events.Event):
    """A saving throw's die has been rolled, and the result isn't final yet (Legendary Resistance
    would step in here). On the unit's board."""

    unit: "base.lib.unit.Unit"
    ability: str
    dc: int
    die: int
    bonus: int

    def decider(self) -> "base.lib.controller.Controller":
        return self.unit.controller

    def succeeded(self) -> bool:
        """True if the die plus the bonus meets the dc."""
        return self.die + self.bonus >= self.dc


@dataclasses.dataclass(frozen=True)
class ConcentrationEnd(base.lib.events.Event):
    """A caster's concentration ended. Published by the spell's effect, on the caster's board."""

    caster: "base.lib.unit.Unit"
    spell: str
    reason: str

    def decider(self) -> "base.lib.controller.Controller":
        return self.caster.controller
