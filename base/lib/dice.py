"""Dice: rolled at random in the simulator, entered by a person in the encounter manager, scripted
in tests (base/docs/design/events.md, section 1; the scripted ones are in base/test/building.py).
The rules code only ever rolls through one."""

import abc
import dataclasses
import random

import base.lib.events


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

    def roll_d20(self, dice: Dice) -> int:
        """The d20 rolled with these dice, with advantage if anything gave it and disadvantage if
        anything gave that."""
        return dice.roll_d20(bool(self.advantage), bool(self.disadvantage))


class Dice(abc.ABC):
    """Rolls dice. A subclass says how one die is rolled."""

    __slots__ = ()

    @abc.abstractmethod
    def roll(self, sides: int) -> int:
        """One die with this many sides: a number from 1 to sides."""

    def roll_d20(self, advantage: bool, disadvantage: bool) -> int:
        """A d20 roll: with advantage the higher of two, with disadvantage the lower, and one die
        when both or neither apply."""
        if advantage == disadvantage:
            result = self.roll(20)
        elif advantage:
            result = max(self.roll(20), self.roll(20))
        else:
            result = min(self.roll(20), self.roll(20))
        return result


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
