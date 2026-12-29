"""Damage: what a hit or a spell deals, and the fixed order it's worked out in
(base/docs/design/events.md, section 3, `damage`). Every change works in exact fractions, and
the total is rounded down once, at the end (the book: "Whenever you divide a number in the game,
round down", read as one rounding of the final number)."""

import collections.abc
import dataclasses
import fractions
import math
import types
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


@dataclasses.dataclass(frozen=True)
class DamageChange(typing.Protocol):
    """Something that changes an amount of damage, such as Uncanny Dodge's halving. A frozen
    dataclass, so reason is declared once here for every kind of change.

    Fields:
        reason: what makes the change, such as "Uncanny Dodge", so the event log can show it.
    """

    reason: str

    def change(self, amount: fractions.Fraction) -> fractions.Fraction:
        """The amount after the change, unrounded."""


@dataclasses.dataclass(frozen=True)
class Add(DamageChange):
    """Damage raised or lowered by a set amount, but not below 0. Heavy Armor Master is Add(-3)."""

    amount: int

    def change(self, amount: fractions.Fraction) -> fractions.Fraction:
        """The amount plus this one's, not below 0."""
        return max(fractions.Fraction(0), amount + self.amount)


@dataclasses.dataclass(frozen=True)
class Multiply(DamageChange):
    """Damage multiplied by a factor, unrounded: the total is rounded once, at the end. Uncanny
    Dodge and resistance are Multiply(0.5), vulnerability Multiply(2), immunity Multiply(0)."""

    factor: float

    def change(self, amount: fractions.Fraction) -> fractions.Fraction:
        """The amount times the factor, not below 0."""
        return max(fractions.Fraction(0), amount * fractions.Fraction(self.factor))


@dataclasses.dataclass(frozen=True)
class Defenses:
    """The damage types a unit resists, is vulnerable to, and is immune to."""

    resistances: frozenset[str]
    vulnerabilities: frozenset[str]
    immunities: frozenset[str]

    def change(self, damage_type: str, amount: fractions.Fraction) -> fractions.Fraction:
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
class DamageChangeCollection:
    """Every change a damage event's modifiers gathered, fixed once the gathering is done:
    changes to one type's damage, and changes to the whole hit's damage. Tuples rather than sets,
    because the order changes are applied in matters, and two equal changes both apply.

    Fields:
        per_type: each damage type's changes, in the order they were gathered. Read-only.
        whole_hit: the changes to the sum of every type, in the order they were gathered.
    """

    per_type: collections.abc.Mapping[str, tuple[DamageChange, ...]]
    whole_hit: tuple[DamageChange, ...]

    @classmethod
    def gathered(
        cls,
        per_type: dict[str, list[DamageChange]],
        whole_hit: list[DamageChange],
    ) -> DamageChangeCollection:
        """The collection of what rules gathered into a damage event's lists, copied so that
        nothing changes it afterwards.

        Arguments:
            per_type: each damage type's changes, as rules added them.
            whole_hit: the whole hit's changes, as rules added them.
        """
        frozen_per_type = {damage_type: tuple(changes) for damage_type, changes in per_type.items()}
        return cls(types.MappingProxyType(frozen_per_type), tuple(whole_hit))


def roll_part(part: DamagePart, critical: bool, dice: base.lib.dice.Dice) -> int:
    """One type's dice rolled, twice as many on a critical hit, plus its flat amount."""
    count = part.dice_count * 2 if critical else part.dice_count
    return sum(dice.roll(part.dice_sides) for _ in range(count)) + part.flat


@dataclasses.dataclass(frozen=True)
class SettledDamage:
    """Damage worked out: each type's amount after its own changes and the target's defenses,
    unrounded, and the total dealt after the whole hit's changes, rounded down once."""

    by_type: dict[str, fractions.Fraction]
    total: int


def settle(
    parts: list[DamagePart],
    changes: DamageChangeCollection,
    defenses: Defenses,
    critical: bool,
    dice: base.lib.dice.Dice,
) -> SettledDamage:
    """Damage in the fixed order: roll each part's dice and add its flat amount, add up the parts
    of each type, apply that type's changes and then the target's defenses to it, add the types
    together, apply the whole hit's changes to that sum, and round down once at the end.

    Arguments:
        parts: the damage's parts; the result has one amount for each type among them.
        changes: what the damage's modifiers event gathered: changes to one type, applied to that
            type, and changes to the whole hit, applied to the sum of the types.
        defenses: the target's resistances, vulnerabilities and immunities, applied to each type
            after its own changes.
        critical: whether every type's dice are rolled twice.
        dice: what rolls the dice: the dealer's, so scripted dice in a test give exact damage.
    """
    rolled: dict[str, int] = {}
    for part in parts:
        rolled[part.damage_type] = rolled.get(part.damage_type, 0) + roll_part(part, critical, dice)
    by_type = {}
    for damage_type, rolled_amount in rolled.items():
        amount = fractions.Fraction(rolled_amount)
        for change in changes.per_type.get(damage_type, ()):
            amount = change.change(amount)
        by_type[damage_type] = defenses.change(damage_type, amount)
    whole = sum(by_type.values(), fractions.Fraction(0))
    for change in changes.whole_hit:
        whole = change.change(whole)
    return SettledDamage(by_type, math.floor(whole))
