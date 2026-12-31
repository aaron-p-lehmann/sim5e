"""Tests of base/lib/dice.py, and of the scripted dice in base/test/building.py that the other
tests roll."""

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


def test_scripted_dice_give_a_good_roll_before_refusing_a_bad_one() -> None:
    """A d8's 3 is given, then the 9 after it is refused."""
    dice = base.test.building.ScriptedDice((3, 9))
    assert dice.roll(8) == 3
    with pytest.raises(ValueError, match="can't roll 9"):
        dice.roll(8)


def test_scripted_dice_refuse_a_bad_roll_whatever_comes_after() -> None:
    """A d8's 9 is refused at once, though a good 3 comes after it."""
    with pytest.raises(ValueError, match="can't roll 9"):
        base.test.building.ScriptedDice((9, 3)).roll(8)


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
    dice = base.test.building.ScriptedDice(rolls)
    assert roll_modifiers(advantage, disadvantage).roll_d20(dice) == expected
    assert next(dice.remaining, None) is None


def roll_modifiers(advantage: bool, disadvantage: bool) -> base.lib.dice.RollModifiers:
    """Modifiers with no bonus, given advantage or disadvantage, or both, by a stand-in source."""
    source = base.test.building.ListensForNothing(base.lib.events.Subscriber())
    return base.lib.dice.RollModifiers(
        (), (source,) if advantage else (), (source,) if disadvantage else ()
    )


@pytest.mark.parametrize(
    ("advantage", "disadvantage", "count"),
    [(False, False, 1), (True, True, 1), (True, False, 2), (False, True, 2)],
)
def test_roll_d20s_rolls_two_only_with_advantage_or_disadvantage_alone(
    advantage: bool, disadvantage: bool, count: int
) -> None:
    dice = base.test.building.ScriptedDice((7, 15))
    assert roll_modifiers(advantage, disadvantage).roll_d20s(dice) == [7, 15][:count]


@pytest.mark.parametrize(
    ("advantage", "disadvantage", "expected"),
    [(False, False, 15), (True, True, 15), (True, False, 15), (False, True, 3)],
)
def test_chosen_takes_the_lowest_only_with_disadvantage_alone(
    advantage: bool, disadvantage: bool, expected: int
) -> None:
    """From 7, 15 and 3, as a rule like Lucky might leave them."""
    assert roll_modifiers(advantage, disadvantage).chosen([7, 15, 3]) == expected
