"""Tests of base/lib/damage.py."""

import fractions

import pytest

import base.lib.damage
import base.lib.dice
import base.test.building

pytestmark = [pytest.mark.damage]

SLASHING = base.lib.damage.DamagePart("slashing", 1, 8, 3)
NO_CHANGES = base.lib.damage.DamageChangeCollection.gathered({}, [])


@pytest.mark.parametrize(
    ("rolls", "critical", "changes", "defenses", "expected"),
    [
        # 5 + 3
        ((5,), False, NO_CHANGES, base.test.building.NO_DEFENSES, 8),
        # A critical hit doubles the dice, not the flat amount: 5 + 4 + 3
        ((5, 4), True, NO_CHANGES, base.test.building.NO_DEFENSES, 12),
        # 8 + 3 = 11, less 3 = 8, resisted = 4, halved = 2
        (
            (8,),
            False,
            base.lib.damage.DamageChangeCollection.gathered(
                {"slashing": [base.lib.damage.Add("Heavy Armor Master", -3)]},
                [base.lib.damage.Multiply("Uncanny Dodge", 0.5)],
            ),
            base.lib.damage.Defenses(frozenset({"slashing"}), frozenset(), frozenset()),
            2,
        ),
        # A change to another type leaves slashing alone; vulnerability doubles: (2 + 3) * 2
        (
            (2,),
            False,
            base.lib.damage.DamageChangeCollection.gathered(
                {"fire": [base.lib.damage.Add("other", -3)]}, []
            ),
            base.lib.damage.Defenses(frozenset(), frozenset({"slashing"}), frozenset()),
            10,
        ),
        # Immunity takes all of it
        (
            (8,),
            False,
            NO_CHANGES,
            base.lib.damage.Defenses(frozenset(), frozenset(), frozenset({"slashing"})),
            0,
        ),
    ],
)
def test_settle_works_damage_out_in_the_fixed_order(
    rolls: tuple[int, ...],
    critical: bool,
    changes: base.lib.damage.DamageChangeCollection,
    defenses: base.lib.damage.Defenses,
    expected: int,
) -> None:
    """Dice and flat amount, that type's changes, defenses, then the whole hit's changes."""
    dice = base.test.building.ScriptedDice(rolls)
    settled = base.lib.damage.settle([SLASHING], changes, defenses, critical, dice)
    assert settled.total == expected


def test_settle_adds_up_parts_of_one_type_before_defenses() -> None:
    """A rapier's 6 + 3 and Sneak Attack's 3 make 12 piercing, which resistance halves to 6 (halving
    each part apart would give 4 + 1)."""
    sneak_attack = base.lib.damage.DamagePart("piercing", 1, 6, 0)
    rapier = base.lib.damage.DamagePart("piercing", 1, 8, 3)
    defenses = base.lib.damage.Defenses(frozenset({"piercing"}), frozenset(), frozenset())
    dice = base.test.building.ScriptedDice((6, 3))
    settled = base.lib.damage.settle([rapier, sneak_attack], NO_CHANGES, defenses, False, dice)
    assert settled.by_type == {"piercing": 6}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (base.lib.damage.Add("Heavy Armor Master", -3), fractions.Fraction(0)),
        (base.lib.damage.Add("bonus", 3), fractions.Fraction(6)),
        (base.lib.damage.Multiply("resistance", 0.5), fractions.Fraction(3, 2)),
        (base.lib.damage.Multiply("vulnerability", 2), fractions.Fraction(6)),
    ],
)
def test_changes_stay_unrounded_and_at_or_above_zero(
    change: base.lib.damage.DamageChange, expected: fractions.Fraction
) -> None:
    """Each change applied to 3 damage."""
    assert change.change(fractions.Fraction(3)) == expected


def test_damage_is_rounded_once_at_the_end() -> None:
    """7 slashing to a creature resistant to slashing, and 7 fire, with Uncanny Dodge: resistance
    makes slashing 3.5, the types add up to 10.5, and Uncanny Dodge halves that to 5.25, rounded
    down to 5."""
    parts = [
        base.lib.damage.DamagePart("slashing", 1, 8, 0),
        base.lib.damage.DamagePart("fire", 1, 8, 0),
    ]
    changes = base.lib.damage.DamageChangeCollection.gathered(
        {}, [base.lib.damage.Multiply("Uncanny Dodge", 0.5)]
    )
    defenses = base.lib.damage.Defenses(frozenset({"slashing"}), frozenset(), frozenset())
    dice = base.test.building.ScriptedDice((7, 7))
    settled = base.lib.damage.settle(parts, changes, defenses, False, dice)
    assert settled.by_type == {"slashing": fractions.Fraction(7, 2), "fire": fractions.Fraction(7)}
    assert settled.total == 5


def test_a_collection_keeps_what_was_gathered_when_it_was_made() -> None:
    """Changes added to the gathering lists after the collection is made don't reach it."""
    per_type: dict[str, list[base.lib.damage.DamageChange]] = {
        "fire": [base.lib.damage.Add("first", -1)]
    }
    whole_hit: list[base.lib.damage.DamageChange] = [base.lib.damage.Multiply("first", 0.5)]
    collection = base.lib.damage.DamageChangeCollection.gathered(per_type, whole_hit)
    per_type["fire"].append(base.lib.damage.Add("later", -1))
    whole_hit.append(base.lib.damage.Multiply("later", 0.5))
    assert collection.per_type == {"fire": (base.lib.damage.Add("first", -1),)}
    assert collection.whole_hit == (base.lib.damage.Multiply("first", 0.5),)
