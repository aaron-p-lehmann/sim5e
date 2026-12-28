"""Damage: what a hit or a spell deals, and the fixed order it's worked out in
(base/docs/design/events.md, section 3, `damage`)."""

import dataclasses
import math
import typing

import base.lib.dice


@dataclasses.dataclass(frozen=True)
class DamagePart:
    """Some damage of one type: its dice and flat amount, kept apart because a critical hit
    doubles the dice and not the flat amount. A flame tongue's fire is DamagePart("fire", 2, 6, 0).
    A hit can hold several parts of one type, such as a rapier's piercing and Sneak Attack's."""

    damage_type: str
    dice_count: int
    dice_sides: int
    flat: int


class DamageChange(typing.Protocol):  # pylint: disable=too-few-public-methods
    """Something that changes an amount of damage, such as Uncanny Dodge's halving."""

    reason: str

    def change(self, amount: int) -> int:
        """The amount after the change."""


@dataclasses.dataclass(frozen=True)
class Add(DamageChange):
    """Damage raised or lowered by a set amount, but not below 0. Heavy Armor Master is Add(-3)."""

    reason: str
    amount: int

    def change(self, amount: int) -> int:
        """The amount plus this one's, not below 0."""
        return max(0, amount + self.amount)


@dataclasses.dataclass(frozen=True)
class Multiply(DamageChange):
    """Damage multiplied by a factor, rounded down, as 5e rounds. Uncanny Dodge and resistance are
    Multiply(0.5), vulnerability Multiply(2), immunity Multiply(0)."""

    reason: str
    factor: float

    def change(self, amount: int) -> int:
        """The amount times the factor, rounded down, not below 0."""
        return max(0, math.floor(amount * self.factor))


@dataclasses.dataclass(frozen=True)
class Defenses:
    """The damage types a unit resists, is vulnerable to, and is immune to."""

    resistances: set[str]
    vulnerabilities: set[str]
    immunities: set[str]

    def change(self, damage_type: str, amount: int) -> int:
        """The amount of this type after immunity, resistance and vulnerability, each a
        Multiply."""
        changes = []
        if damage_type in self.immunities:
            changes.append(Multiply("immunity", 0))
        else:
            if damage_type in self.resistances:
                changes.append(Multiply("resistance", 0.5))
            if damage_type in self.vulnerabilities:
                changes.append(Multiply("vulnerability", 2))
        for change in changes:
            amount = change.change(amount)
        return amount


@dataclasses.dataclass(frozen=True)
class DamageChanges:
    """What gathering a damage event's modifiers collects: changes to one type's damage, and
    changes to the whole hit's damage."""

    per_type: dict[str, list[DamageChange]]
    whole_hit: list[DamageChange]


def roll_part(part: DamagePart, critical: bool, dice: base.lib.dice.Dice) -> int:
    """One type's dice rolled, twice as many on a critical hit, plus its flat amount."""
    count = part.dice_count * 2 if critical else part.dice_count
    return sum(dice.roll(part.dice_sides) for _ in range(count)) + part.flat


def settle(
    parts: list[DamagePart],
    changes: DamageChanges,
    defenses: Defenses,
    critical: bool,
    dice: base.lib.dice.Dice,
) -> dict[str, int]:
    """The damage of each type, in the fixed order: roll each part's dice and add its flat amount,
    add up the parts of each type, then that type's changes, then the whole hit's changes, then the
    target's defenses.

    The whole hit's changes are applied to each type in turn, so the defenses can still go type by
    type after them.

    Arguments:
        parts: the damage's parts; the result has one amount for each type among them.
        changes: what the damage's modifiers event gathered: changes to one type, applied to that
            type, and changes to the whole hit, applied to every type.
        defenses: the target's resistances, vulnerabilities and immunities, applied last.
        critical: whether every type's dice are rolled twice.
        dice: what rolls the dice: the dealer's, so scripted dice in a test give exact damage.
    """
    rolled: dict[str, int] = {}
    for part in parts:
        rolled[part.damage_type] = rolled.get(part.damage_type, 0) + roll_part(part, critical, dice)
    amounts = {}
    for damage_type, amount in rolled.items():
        for change in changes.per_type.get(damage_type, []):
            amount = change.change(amount)
        for change in changes.whole_hit:
            amount = change.change(amount)
        amounts[damage_type] = defenses.change(damage_type, amount)
    return amounts
