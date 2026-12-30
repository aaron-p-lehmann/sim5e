"""Tests of base/lib/dice.py, and of the scripted dice in base/test/building.py that the other
tests roll."""

import dataclasses
import random

import pytest

import base.lib.dice
import base.lib.events
import base.test.building

pytestmark = [pytest.mark.dice]


def test_random_dice_with_one_seed_roll_the_same() -> None:
    first = base.lib.dice.RandomDice(random.Random(7))
    second = base.lib.dice.RandomDice(random.Random(7))
    assert [first.roll(20) for _ in range(10)] == [second.roll(20) for _ in range(10)]


@pytest.mark.parametrize(
    ("rolls", "message"), [((), "No scripted roll left"), ((9,), "can't roll 9")]
)
def test_scripted_dice_refuse_a_roll_they_cannot_give(rolls: tuple[int, ...], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        base.test.building.ScriptedDice(rolls).roll(8)


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class GivesAdvantageOrDisadvantage(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """A source of advantage or disadvantage that listens for nothing, so a test can build
    RollModifiers by hand."""

    def start(self) -> None:
        """Nothing to listen for."""


@pytest.mark.parametrize(
    ("advantage", "disadvantage", "rolls", "expected"),
    [
        (False, False, (7,), 7),
        (True, True, (7,), 7),
        (True, False, (7, 15), 15),
        (False, True, (7, 15), 7),
    ],
)
def test_roll_d20_takes_the_die_that_advantage_and_disadvantage_call_for(
    advantage: bool, disadvantage: bool, rolls: tuple[int, ...], expected: int
) -> None:
    """Every die rolled is used up, and the right one is kept."""
    source = GivesAdvantageOrDisadvantage(base.lib.events.Subscriber())
    roll = base.lib.dice.RollModifiers(
        (), (source,) if advantage else (), (source,) if disadvantage else ()
    )
    dice = base.test.building.ScriptedDice(rolls)
    assert roll.roll_d20(dice) == expected
    assert next(dice.remaining, None) is None
