"""Tests of base/lib/damage.py, and of base/lib/unit.py's HitPoints."""

import pytest

import base.lib.damage
import base.lib.dice
import base.lib.unit

pytestmark = [pytest.mark.damage]

SLASHING = base.lib.damage.DamagePart("slashing", 1, 8, 3)
NO_DEFENSES = base.lib.damage.Defenses(set(), set(), set())


@pytest.mark.parametrize(
    ("rolls", "critical", "changes", "defenses", "expected"),
    [
        # 5 + 3
        ([5], False, base.lib.damage.DamageChanges({}, []), NO_DEFENSES, 8),
        # A critical hit doubles the dice, not the flat amount: 5 + 4 + 3
        ([5, 4], True, base.lib.damage.DamageChanges({}, []), NO_DEFENSES, 12),
        # 8 + 3 = 11, less 3 = 8, halved = 4, resisted = 2
        (
            [8],
            False,
            base.lib.damage.DamageChanges(
                {"slashing": [base.lib.damage.Add("Heavy Armor Master", -3)]},
                [base.lib.damage.Multiply("Uncanny Dodge", 0.5)],
            ),
            base.lib.damage.Defenses({"slashing"}, set(), set()),
            2,
        ),
        # A change to another type leaves slashing alone; vulnerability doubles: (2 + 3) * 2
        (
            [2],
            False,
            base.lib.damage.DamageChanges({"fire": [base.lib.damage.Add("other", -3)]}, []),
            base.lib.damage.Defenses(set(), {"slashing"}, set()),
            10,
        ),
        # Immunity takes all of it
        (
            [8],
            False,
            base.lib.damage.DamageChanges({}, []),
            base.lib.damage.Defenses(set(), set(), {"slashing"}),
            0,
        ),
    ],
)
def test_settle_works_damage_out_in_the_fixed_order(
    rolls: list[int],
    critical: bool,
    changes: base.lib.damage.DamageChanges,
    defenses: base.lib.damage.Defenses,
    expected: int,
) -> None:
    """Dice and flat amount, that type's changes, the whole hit's changes, then defenses."""
    dice = base.lib.dice.ScriptedDice(rolls)
    amounts = base.lib.damage.settle([SLASHING], changes, defenses, critical, dice)
    assert amounts == {"slashing": expected}


def test_settle_adds_up_parts_of_one_type_before_defenses() -> None:
    """A rapier's 6 + 3 and Sneak Attack's 3 make 12 piercing, which resistance halves to 6 (halving
    each part apart would give 4 + 1)."""
    sneak_attack = base.lib.damage.DamagePart("piercing", 1, 6, 0)
    rapier = base.lib.damage.DamagePart("piercing", 1, 8, 3)
    defenses = base.lib.damage.Defenses({"piercing"}, set(), set())
    changes = base.lib.damage.DamageChanges({}, [])
    dice = base.lib.dice.ScriptedDice([6, 3])
    amounts = base.lib.damage.settle([rapier, sneak_attack], changes, defenses, False, dice)
    assert amounts == {"piercing": 6}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (base.lib.damage.Add("Heavy Armor Master", -3), 0),
        (base.lib.damage.Add("bonus", 3), 5),
        (base.lib.damage.Multiply("resistance", 0.5), 1),
        (base.lib.damage.Multiply("vulnerability", 2), 4),
    ],
)
def test_changes_round_down_and_stay_at_or_above_zero(
    change: base.lib.damage.DamageChange, expected: int
) -> None:
    """Each change applied to 2 damage."""
    assert change.change(2) == expected


@pytest.mark.parametrize(
    ("current", "temporary", "amount", "expected_current", "expected_temporary"),
    [(20, 5, 3, 20, 2), (20, 5, 8, 17, 0), (4, 0, 9, 0, 0)],
)
def test_hit_points_lose_temporary_first_and_stop_at_zero(
    current: int, temporary: int, amount: int, expected_current: int, expected_temporary: int
) -> None:
    hit_points = base.lib.unit.HitPoints(current, temporary)
    hit_points.lose(amount)
    assert (hit_points.current, hit_points.temporary) == (expected_current, expected_temporary)
