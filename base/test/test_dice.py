"""Tests of base/lib/dice.py."""

import itertools
import random

import pytest

import base.lib.dice

pytestmark = [pytest.mark.dice]


def test_random_dice_with_one_seed_roll_the_same() -> None:
    first = base.lib.dice.RandomDice(random.Random(7))
    second = base.lib.dice.RandomDice(random.Random(7))
    assert [first.roll(20) for _ in range(10)] == [second.roll(20) for _ in range(10)]


@pytest.mark.parametrize(
    ("rolls", "message"), [([], "No scripted roll left"), ([9], "can't roll 9")]
)
def test_scripted_dice_refuse_a_roll_they_cannot_give(rolls: list[int], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        base.lib.dice.ScriptedDice(rolls).roll(8)


def test_scripted_dice_take_an_endless_iterable() -> None:
    """ScriptedDice reads its rolls one at a time, so an endless iterable never runs out."""
    dice = base.lib.dice.ScriptedDice(itertools.repeat(7))
    assert [dice.roll(8) for _ in range(100)] == [7] * 100


@pytest.mark.parametrize(
    ("advantage", "disadvantage", "rolls", "expected"),
    [
        (False, False, [7], 7),
        (True, True, [7], 7),
        (True, False, [7, 15], 15),
        (False, True, [7, 15], 7),
    ],
)
def test_roll_d20_takes_the_die_that_advantage_and_disadvantage_call_for(
    advantage: bool, disadvantage: bool, rolls: list[int], expected: int
) -> None:
    """Every die rolled is used up, and the right one is kept."""
    dice = base.lib.dice.ScriptedDice(rolls)
    assert dice.roll_d20(advantage, disadvantage) == expected
    assert next(dice.rolls, None) is None
