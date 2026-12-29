"""Dice: rolled at random in the simulator, entered by a person in the encounter manager, scripted
in tests (base/docs/design/events.md, section 1). The rules code only ever rolls through one."""

import abc
import collections.abc
import dataclasses
import random


@dataclasses.dataclass(slots=True)
class RollModifiers:
    """What's gathered for a d20 roll (an attack roll or a saving throw) before it's made.

    bonus: added to the d20, such as a weapon's attack bonus or a saving throw bonus.
    advantage, disadvantage: the reasons for each; any reason at all counts.
    bonus_dice: the sizes of dice rolled after the d20 and added to it, such as Bless's 4.
    """

    bonus: int
    advantage: list[str]
    disadvantage: list[str]
    bonus_dice: list[int]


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


@dataclasses.dataclass(slots=True)
class RandomDice(Dice):
    """Dice rolled at random, from a seed, so a run can be repeated."""

    seed: int
    generator: random.Random = dataclasses.field(init=False)

    def __post_init__(self) -> None:
        self.generator = random.Random(self.seed)

    def roll(self, sides: int) -> int:
        """One die with this many sides, at random."""
        return self.generator.randint(1, sides)


@dataclasses.dataclass(slots=True)
class ScriptedDice(Dice):
    """Dice that give the rolls they were given, in order, for tests. The rolls can be any
    iterable, endless ones too, such as itertools.repeat(7)."""

    scripted: dataclasses.InitVar[collections.abc.Iterable[int]]
    rolls: collections.abc.Iterator[int] = dataclasses.field(init=False)

    def __post_init__(self, scripted: collections.abc.Iterable[int]) -> None:
        self.rolls = iter(scripted)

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
