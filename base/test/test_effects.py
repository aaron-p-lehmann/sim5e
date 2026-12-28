"""Component tests of base/lib/effects.py: Shield, Uncanny Dodge and concentration on real
attacks, with scripted dice and controller answers."""

import pytest

import base.lib.effects
import base.lib.event_kinds
import base.lib.event_log
import base.lib.events
import base.lib.fight
import base.lib.unit
import base.test.building
import base.test.test_attacks

pytestmark = [pytest.mark.effects]


def new_fight(
    attacker_rolls: list[int],
    target_rolls: list[int],
    use_shield: bool,
    use_uncanny_dodge: bool,
    nesting_limit: int = 10,
) -> tuple[base.lib.fight.Fight, base.lib.event_log.EventLog]:
    """A fight between an attacker and a target with these rolls and these answers, with a log of
    the target's board. The target's controller says no past the nesting limit."""
    core = base.test.building.new_core(nesting_limit)
    attacker = base.test.building.new_unit(
        core, "attacker", attacker_rolls, base.test.building.new_settings(False, False, False)
    )
    target = base.test.building.new_unit(
        core,
        "target",
        target_rolls,
        base.test.building.new_settings(use_shield, use_uncanny_dodge, False),
    )
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    log = base.lib.event_log.EventLog()
    log.watch(target.board, base.test.test_attacks.UNIT_KINDS)
    return fight, log


def test_shield_turns_a_hit_into_a_miss_and_lasts_until_the_casters_turn() -> None:
    """12 + 5 = 17 hits armor class 15, and Shield makes it 20. The second attack meets the same
    20 without a reaction, and the caster's turn ends Shield and gives the reaction back."""
    # 12 + 5 = 17 hits armor class 15; Shield makes it 20
    fight, log = new_fight([12, 12], [], True, False)
    attacker, target = fight.initiative
    target.add_subscription(base.lib.effects.ShieldReaction(target, fight))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"
    assert not target.reaction_available
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"
    fight.start_turn(target)
    assert target.reaction_available
    assert not [
        subscription
        for subscription in target.subscriptions
        if isinstance(subscription, base.lib.effects.ShieldArmor)
    ]


@pytest.mark.parametrize("attacker_rolls", [[20, 6, 2], [18, 6]])
def test_shield_is_not_cast_when_it_would_not_turn_the_hit_into_a_miss(
    attacker_rolls: list[int],
) -> None:
    fight, _ = new_fight(attacker_rolls, [], True, False)
    attacker, target = fight.initiative
    target.add_subscription(base.lib.effects.ShieldReaction(target, fight))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.reaction_available


def test_uncanny_dodge_halves_one_attack_a_round() -> None:
    # 7 + 3 = 10, halved to 5; the second hit's 10 is whole
    fight, _ = new_fight([12, 7, 12, 7], [], False, True)
    attacker, target = fight.initiative
    target.add_subscription(base.lib.effects.UncannyDodge(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5 - 10


def test_uncanny_dodge_is_not_used_when_the_controller_says_no() -> None:
    fight, _ = new_fight([12, 7], [], False, False)
    attacker, target = fight.initiative
    target.add_subscription(base.lib.effects.UncannyDodge(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10
    assert target.reaction_available


def test_shield_spends_the_reaction_uncanny_dodge_would_need() -> None:
    # The first attack is Shielded; the second hits through Shield and isn't halved
    fight, _ = new_fight([12, 18, 7], [], True, True)
    attacker, target = fight.initiative
    target.add_subscription(base.lib.effects.ShieldReaction(target, fight))
    target.add_subscription(base.lib.effects.UncannyDodge(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10


@pytest.mark.parametrize(
    ("target_rolls", "kept"),
    # dc 10 against +2: 8 + 2 meets it, 7 + 2 doesn't
    [([8], True), ([7], False)],
)
def test_damage_calls_for_a_concentration_saving_throw(
    target_rolls: list[int], kept: bool
) -> None:
    """9 damage makes the dc 10, against the target's +2: a roll of 8 keeps the spell, 7 ends it."""
    fight, log = new_fight([12, 6], target_rolls, False, False)
    attacker, target = fight.initiative
    concentration = base.lib.effects.Concentration(target, "Hold Person")
    target.add_subscription(concentration)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    ended = [] if kept else ["ConcentrationEnd"]
    assert log.kind_names() == [
        "AttackModifiers",
        "Attack",
        "Hit",
        "DamageModifiers",
        "Damage",
        "SavingThrowModifiers",
        "SavingThrow",
    ] + ended
    assert (concentration in target.subscriptions) is kept


def test_a_saving_throw_stopped_at_the_nesting_limit_leaves_concentration_as_it_was() -> None:
    # The attack and its damage start at depth 0; the saving throw would be inside the damage
    fight, log = new_fight([12, 6], [], False, False, nesting_limit=1)
    attacker, target = fight.initiative
    concentration = base.lib.effects.Concentration(target, "Hold Person")
    target.add_subscription(concentration)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Damage"
    assert concentration in target.subscriptions


def test_damage_reduced_to_nothing_calls_for_no_concentration_saving_throw() -> None:
    fight, log = new_fight([12, 6], [], False, False)
    attacker, target = fight.initiative
    target.stats.defenses.immunities.add("slashing")
    target.add_subscription(base.lib.effects.Concentration(target, "Hold Person"))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Damage"


class TurnStartChoice(base.lib.events.Subscription):
    """A choice that hears every turn start on a fight's board and keeps it, so a test can see the
    order choices on one board are put in."""

    is_choice = True

    def __init__(self, owner: base.lib.unit.Unit, fight: base.lib.fight.Fight) -> None:
        super().__init__(owner)
        self.fight = fight
        self.heard: list[base.lib.event_kinds.TurnStart] = []

    def start(self) -> None:
        self.listen(self.fight.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def turn_start(self, event: base.lib.event_kinds.TurnStart) -> None:
        """Keep the turn start."""
        self.heard.append(event)


def test_choices_in_one_event_go_in_initiative_order_from_whose_turn_it_is() -> None:
    """Three units' choices, started out of order, are ordered by the controller of whose turn it
    is: that unit first, then the rest in initiative order."""
    core = base.test.building.new_core(10)
    settings = base.test.building.new_settings(False, False, False)
    first, second, third = [
        base.test.building.new_unit(core, name, [], settings)
        for name in ("first", "second", "third")
    ]
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [first, second, third])
    for unit in (third, first, second):
        unit.add_subscription(TurnStartChoice(unit, fight))
    listenings = [
        listening
        for listening in fight.board.listenings
        if isinstance(listening.subscription, TurnStartChoice)
    ]
    fight.start_turn(second)
    ordered = core.order_chooser(base.lib.event_kinds.TurnStart(second), listenings)
    assert [listening.subscription.owner for listening in ordered] == [second, third, first]
