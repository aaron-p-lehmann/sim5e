"""Dice: rolled at random in the simulator, entered by a person in the encounter manager, scripted
in tests (base/docs/design/events.md, section 1; the scripted ones are in base/test/building.py).
The rules code only ever rolls through one."""

import dataclasses
import enum
import random
import typing

import base.lib.events


class D20RollKind(enum.Enum):
    """What a d20 is rolled for: the book's three d20 rolls. Rules that act on any d20 roll, like
    Lucky, read it to see whether this one is theirs."""

    ATTACK_ROLL = enum.auto()
    ABILITY_CHECK = enum.auto()
    SAVING_THROW = enum.auto()


@dataclasses.dataclass(frozen=True, slots=True)
class RollGathering:
    """The lists rules gather a d20 roll's modifiers into (an attack roll or a saving throw),
    while its modifiers event is published. Once that's done, the roller makes RollModifiers from
    them, and only that goes on.

    bonuses: added to the d20. The first is the roll's own, such as a weapon's attack bonus or a
        saving throw bonus; rules append theirs after it. A rule with a die of its own, like
        Bless's d4, rolls it and appends the number.
    advantage, disadvantage: the subscriptions that give each, such as Pack Tactics or the
        target's Dodge, so a rule can see what gave it; any one at all counts.
    """

    bonuses: list[int]
    advantage: list[base.lib.events.Subscription[base.lib.events.Subscriber]]
    disadvantage: list[base.lib.events.Subscription[base.lib.events.Subscriber]]


@dataclasses.dataclass(frozen=True, slots=True)
class RollModifiers:
    """A d20 roll's modifiers as gathered, fixed: what the die is rolled with and what the
    adjudication adds to it. The fields are RollGathering's, as tuples."""

    bonuses: tuple[int, ...]
    advantage: tuple[base.lib.events.Subscription[base.lib.events.Subscriber], ...]
    disadvantage: tuple[base.lib.events.Subscription[base.lib.events.Subscriber], ...]

    @classmethod
    def gathered(cls, gathering: RollGathering) -> RollModifiers:
        """The modifiers rules gathered into these lists, copied so nothing changes them after."""
        return cls(
            tuple(gathering.bonuses), tuple(gathering.advantage), tuple(gathering.disadvantage)
        )

    def bonus(self) -> int:
        """Every bonus gathered, added up."""
        return sum(self.bonuses)

    def roll_d20s(self, dice: Dice) -> list[int]:
        """The d20s these modifiers call for, rolled with these dice: two with advantage or with
        disadvantage, and one when both or neither apply."""
        count = 1 if bool(self.advantage) == bool(self.disadvantage) else 2
        return [dice.roll(20) for _ in range(count)]

    def chosen(self, d20s: list[int]) -> int:
        """The die the roller uses from these d20s: the lowest with disadvantage alone, and the
        highest otherwise. A rule like Lucky changes the values in the list before this
        chooses."""
        if self.disadvantage and not self.advantage:
            result = min(d20s)
        else:
            result = max(d20s)
        return result

    def roll_d20(self, dice: Dice) -> int:
        """One die chosen from the d20s rolled with these dice, for a roll that gives no rule a
        chance at its dice, like a campaign's confirming roll."""
        return self.chosen(self.roll_d20s(dice))


class Dice(typing.Protocol):
    """Rolls dice. A class that names this as its base says how one die is rolled."""

    __slots__ = ()

    def roll(self, sides: int) -> int:
        """One die with this many sides: a number from 1 to sides."""


@dataclasses.dataclass(frozen=True, slots=True)
class RandomDice(Dice):
    """Dice rolled at random.

    Fields:
        generator: what rolls them. Made from a seed, as random.Random(seed), so a run can be
            repeated.
    """

    generator: random.Random

    def roll(self, sides: int) -> int:
        """One die with this many sides, at random."""
        return self.generator.randint(1, sides)
