"""Tests of base/lib/event_kinds.py's own methods: what an attack's events say about themselves,
apart from the attack that publishes them."""

import pytest

import base.lib.attacks
import base.lib.event_kinds
import base.lib.events
import base.test.building

pytestmark = [pytest.mark.attacks]


def potential_hit(
    outcome: base.lib.event_kinds.HitOutcome,
    rerolls: list[base.lib.events.Subscription[base.lib.events.Subscriber]],
    downgrades: list[base.lib.events.Subscription[base.lib.events.Subscriber]],
) -> base.lib.event_kinds.PotentialHit:
    """A PotentialHit of a 12 with this outcome and these rules in its lists."""
    fight, _ = base.test.building.new_fight(())
    attacker, target = fight.initiative
    defense = base.test.building.longsword_defense(attacker, target)
    roll = base.test.building.LONGSWORD_ROLL
    return base.lib.event_kinds.PotentialHit(
        defense.attack, defense, roll, 12, outcome, rerolls, downgrades
    )


# A rule to put in a PotentialHit's lists
RULE = base.test.building.ListensForNothing(base.lib.events.Subscriber())


@pytest.mark.parametrize(
    ("outcome", "downgrades", "is_hit", "is_critical"),
    [
        (base.lib.event_kinds.HitOutcome.MISS, [], False, False),
        (base.lib.event_kinds.HitOutcome.HIT, [], True, False),
        (base.lib.event_kinds.HitOutcome.CRITICAL_HIT, [], True, True),
        (base.lib.event_kinds.HitOutcome.CRITICAL_HIT, [RULE], True, False),
    ],
)
def test_a_potential_hit_says_whether_it_hit_and_whether_critically(
    outcome: base.lib.event_kinds.HitOutcome,
    downgrades: list[base.lib.events.Subscription[base.lib.events.Subscriber]],
    is_hit: bool,
    is_critical: bool,
) -> None:
    """A critical hit with a rule in its downgrades is a plain hit."""
    event = potential_hit(outcome, [], downgrades)
    assert (event.is_hit(), event.is_critical()) == (is_hit, is_critical)


@pytest.mark.parametrize(("rerolls", "is_rerolled"), [([], False), ([RULE], True)])
def test_a_potential_hit_is_rerolled_when_a_rule_asks(
    rerolls: list[base.lib.events.Subscription[base.lib.events.Subscriber]], is_rerolled: bool
) -> None:
    event = potential_hit(base.lib.event_kinds.HitOutcome.HIT, rerolls, [])
    assert event.is_rerolled() is is_rerolled


def test_the_lowest_critical_is_the_lowest_any_rule_gave() -> None:
    """Ranges don't stack: 20, 19 and 18 make 18, not 16."""
    fight, _ = base.test.building.new_fight(())
    attacker, target = fight.initiative
    modifiers = base.test.building.longsword_defense(attacker, target).attack
    modifiers.critical_from.extend([19, 18])
    assert modifiers.lowest_critical() == 18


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
            attacker, target, modifiers.to_hit_attack, rules, modifiers.roll, [20]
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
