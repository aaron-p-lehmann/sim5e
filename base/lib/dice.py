"""Dice: rolled at random in the simulator, entered by a person in the encounter manager, scripted
in tests (base/docs/design/events.md, section 1). The rules code only ever rolls through one."""

import abc
import collections.abc
import random


class Dice(abc.ABC):
    """Rolls dice. A subclass says how one die is rolled."""

    @abc.abstractmethod
    def roll(self, sides: int) -> int:
        """One die with this many sides: a number from 1 to sides."""

    def roll_d20(self, advantage: bool, disadvantage: bool) -> int:
        """A d20 roll: with advantage the higher of two, with disadvantage the lower, and one die
        when both or neither apply."""
        if advantage and not disadvantage:
            result = max(self.roll(20), self.roll(20))
        else:
            result = (
                min(self.roll(20), self.roll(20))
                if disadvantage and not advantage
                else self.roll(20)
            )
        return result


class RandomDice(Dice):
    """Dice rolled at random, from a seed, so a run can be repeated."""

    def __init__(self, seed: int) -> None:
        self.random = random.Random(seed)

    def roll(self, sides: int) -> int:
        """One die with this many sides, at random."""
        return self.random.randint(1, sides)


class ScriptedDice(Dice):
    """Dice that give the rolls they were given, in order, for tests. The rolls can be any
    iterable, endless ones too, such as itertools.repeat(7)."""

    def __init__(self, rolls: collections.abc.Iterable[int]) -> None:
        self.rolls = iter(rolls)

    def roll(self, sides: int) -> int:
        """The next scripted roll. Raises ValueError if there's none left, or if it can't come up
        on a die with this many sides."""
        try:
            rolled = next(self.rolls)
        except StopIteration as error:
            raise ValueError(f"No scripted roll left for a d{sides}") from error
        if not 1 <= rolled <= sides:
            raise ValueError(f"A d{sides} can't roll {rolled}")
        return rolled
