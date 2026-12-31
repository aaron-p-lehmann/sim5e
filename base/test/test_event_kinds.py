"""Tests of base/lib/event_kinds.py's own methods: what an attack's events say about themselves,
apart from the attack that publishes them."""

import pytest

import base.lib.attacks
import base.lib.event_kinds
import base.test.building

pytestmark = [pytest.mark.event_kinds, pytest.mark.attacks]


@pytest.mark.parametrize(
    ("outcome", "is_hit", "is_critical"),
    [
        (base.lib.event_kinds.HitOutcome.MISS, False, False),
        (base.lib.event_kinds.HitOutcome.HIT, True, False),
        (base.lib.event_kinds.HitOutcome.CRITICAL_HIT, True, True),
    ],
)
def test_a_potential_hit_says_whether_it_hit_and_whether_critically(
    outcome: base.lib.event_kinds.HitOutcome, is_hit: bool, is_critical: bool
) -> None:
    """A miss is neither; a hit is a hit; a critical hit is both. No rule has asked for a
    reroll when it's made."""
    fight, _ = base.test.building.new_fight(())
    attacker, target = fight.initiative
    defense = base.test.building.longsword_defense(attacker, target)
    event = base.lib.event_kinds.PotentialHit(
        defense.attack, defense, base.test.building.LONGSWORD_ROLL, 12, outcome
    )
    assert (event.is_hit(), event.is_critical()) == (is_hit, is_critical)
    assert not event.reroll


@pytest.mark.parametrize(
    ("hit_margin", "is_hit"),
    # A tie: 10 + 5 = 15 against armor class 15
    [(0, True), (1, False)],
)
def test_an_adjudication_hits_when_its_margin_reaches_the_hit_margin(
    hit_margin: int, is_hit: bool
) -> None:
    """The book's margin of 0 lets a tie hit; a margin of 1, where the defender wins ties,
    doesn't."""
    fight, _ = base.test.building.new_fight(())
    attacker, target = fight.initiative
    defense = base.test.building.longsword_defense(attacker, target)
    modifiers = defense.attack
    rules = base.lib.attacks.AttackRules(hit_margin)
    adjudication = base.lib.event_kinds.AttackAdjudication(
        base.lib.event_kinds.AttackModifiers(
            attacker, target, modifiers.to_hit_attack, rules, modifiers.roll, 20
        ),
        defense,
        10,
        base.test.building.LONGSWORD_ROLL,
        15,
        [],
        [],
    )
    assert adjudication.margin() == 0
    assert adjudication.is_hit() is is_hit
