"""Dice: rolled at random in the simulator, entered by a person in the encounter manager, scripted
in tests (base/docs/design/events.md, section 1; the scripted ones are in base/test/building.py).
The rules code only ever rolls through one."""

import abc
import dataclasses
import random

import base.lib.events


@dataclasses.dataclass(frozen=True, slots=True)
class RollModifiers:
    """What's gathered for a d20 roll (an attack roll or a saving throw) before it's made. Rules
    append to the lists while the modifiers event is published; nothing changes them after.

    bonuses: added to the d20. The first is the roll's own, such as a weapon's attack bonus or a
        saving throw bonus; rules append theirs after it. A rule with a die of its own, like
        Bless's d4, rolls it and appends the number.
    advantage, disadvantage: the subscriptions that give each, such as Pack Tactics or the
        target's Dodge, so a rule can see what gave it; any one at all counts.
    """

    bonuses: list[int]
    advantage: list[base.lib.events.Subscription[base.lib.events.Subscriber]]
    disadvantage: list[base.lib.events.Subscription[base.lib.events.Subscriber]]

    def bonus(self) -> int:
        """Every bonus gathered, added up."""
        return sum(self.bonuses)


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
