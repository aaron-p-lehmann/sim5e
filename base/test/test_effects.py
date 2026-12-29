"""Component tests of base/lib/effects.py: Shield, Uncanny Dodge, concentration and Bless on
real attacks and saving throws, with scripted dice and controller answers."""

import dataclasses

import pytest

import base.lib.attacks
import base.lib.damage
import base.lib.effects
import base.lib.event_kinds
import base.lib.events
import base.lib.fight
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.effects]


class HoldsConcentration(base.lib.effects.Concentration):
    """A concentration spell with nothing of its own, so a test sees concentration alone."""

    spell = "Hold Person"

    def start_spell(self) -> None:
        """Nothing to listen for beyond what ends it."""


def new_fight(
    attacker_rolls: list[int],
    target_rolls: list[int],
) -> tuple[base.lib.fight.Fight, base.test.building.TestRecorder]:
    """A fight between an attacker and a target with these rolls, with a log of every
    publication."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    attacker = base.test.building.new_unit(core, "attacker", attacker_rolls)
    target = base.test.building.new_unit(core, "target", target_rolls)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    return fight, log


def give_reaction(
    unit: base.lib.unit.Unit, *options: base.lib.effects.ReactionOption
) -> base.lib.effects.Reaction:
    """Give unit a reaction with these options, and return it so a test can ask if it's ready."""
    reaction = base.lib.effects.Reaction(unit, list(options))
    unit.add_subscription(reaction)
    return reaction


def test_shield_turns_a_hit_into_a_miss_and_lasts_until_the_casters_turn() -> None:
    """12 + 5 = 17 hits armor class 15, and Shield makes it 20. The second attack meets the same
    20 without a reaction, and the caster's turn ends Shield and gives the reaction back."""
    # 12 + 5 = 17 hits armor class 15; Shield makes it 20
    fight, log = new_fight([12, 12], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.lib.effects.ShieldReaction(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"
    assert not reaction.is_ready()
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"
    fight.start_turn(target)
    assert reaction.is_ready()
    assert not [
        subscription
        for subscription in target.subscriptions
        if isinstance(subscription, base.lib.effects.ShieldArmor)
    ]


def test_a_second_attack_before_the_reaction_is_back_gets_no_shield() -> None:
    """12 + 5 = 17 is Shielded into a miss against 20. The second attack's 17 + 5 = 22 hits that
    20; a second Shield would make it 25, but the reaction is spent, so 6 + 3 lands. Once the
    caster's turn starts, Shield's +5 is gone and the reaction is back: 13 + 5 = 18 against 15 is
    Shielded into a miss again."""
    fight, log = new_fight([12, 17, 6, 13], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.lib.effects.ShieldReaction(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Damage"
    assert target.hit_points.current == 20 - 9
    fight.start_turn(target)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"
    assert not reaction.is_ready()


def test_shield_raises_the_armor_class_in_the_adjudication_and_the_attack_is_settled_once() -> None:
    """Shield adds 5 during the adjudication, so the one Attack published is the miss against
    armor class 20."""
    fight, log = new_fight([12], [])
    attacker, target = fight.initiative
    give_reaction(target, base.lib.effects.ShieldReaction(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names() == base.test.building.MISS_EVENTS
    attack = log.publications()[3].event
    assert isinstance(attack, base.lib.event_kinds.Attack)
    assert (attack.hits, attack.armor_class) == (False, 20)


def test_shield_is_not_cast_against_an_attack_that_already_misses() -> None:
    """3 + 5 = 8 misses armor class 15 without Shield, so the caster keeps its reaction and the
    attack is settled against plain 15."""
    fight, log = new_fight([3], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.lib.effects.ShieldReaction(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert reaction.is_ready()
    attack = log.publications()[3].event
    assert isinstance(attack, base.lib.event_kinds.Attack)
    assert (attack.hits, attack.armor_class) == (False, 15)


def test_shield_ignores_the_casters_own_attacks() -> None:
    """The caster's attack is adjudicated on its own board too, but Shield only guards the
    caster: 12 + 5 = 17 still hits armor class 15."""
    fight, _ = new_fight([12, 6], [])
    attacker, target = fight.initiative
    reaction = give_reaction(attacker, base.lib.effects.ShieldReaction(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert reaction.is_ready()
    assert target.hit_points.current == 20 - 9


@pytest.mark.parametrize("attacker_rolls", [[20, 6, 2], [18, 6]])
def test_shield_is_not_cast_when_it_would_not_turn_the_hit_into_a_miss(
    attacker_rolls: list[int],
) -> None:
    fight, _ = new_fight(attacker_rolls, [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.lib.effects.ShieldReaction(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert reaction.is_ready()


def test_uncanny_dodge_halves_one_attack_a_round() -> None:
    # 7 + 3 = 10, halved to 5; the second hit's 10 is whole
    fight, _ = new_fight([12, 7, 12, 7], [])
    attacker, target = fight.initiative
    give_reaction(target, base.lib.effects.UncannyDodge(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5 - 10


def test_the_reaction_comes_back_when_its_owners_turn_starts() -> None:
    """Uncanny Dodge halves the first hit, 7 + 3 = 10 to 5. The rogue's turn starts, so the
    reaction is back and halves the next hit too."""
    fight, _ = new_fight([12, 7, 12, 7], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.lib.effects.UncannyDodge(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert not reaction.is_ready()
    fight.start_turn(target)
    assert reaction.is_ready()
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5 - 5


def test_uncanny_dodge_is_not_used_when_its_setting_says_no() -> None:
    fight, _ = new_fight([12, 7], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.lib.effects.UncannyDodge(False))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10
    assert reaction.is_ready()


def test_shield_spends_the_reaction_uncanny_dodge_would_need() -> None:
    # The first attack is Shielded; the second hits through Shield and isn't halved
    fight, _ = new_fight([12, 18, 7], [])
    attacker, target = fight.initiative
    give_reaction(
        target, base.lib.effects.ShieldReaction(True), base.lib.effects.UncannyDodge(True)
    )
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10


def test_uncanny_dodge_spends_the_reaction_shield_would_need() -> None:
    """18 + 5 = 23 hits, and Shield can't stop it (23 beats 20), so Uncanny Dodge halves its 7 + 3
    to 5. The second attack's 12 + 5 = 17 is one Shield would turn into a miss, but the reaction
    is spent, so its 10 lands whole."""
    fight, _ = new_fight([18, 7, 12, 7], [])
    attacker, target = fight.initiative
    reaction = give_reaction(
        target, base.lib.effects.ShieldReaction(True), base.lib.effects.UncannyDodge(True)
    )
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5 - 10
    assert not reaction.is_ready()


@pytest.mark.parametrize(
    ("target_rolls", "kept"),
    # dc 10 against +2: 8 + 2 meets it, 7 + 2 doesn't
    [([8], True), ([7], False)],
)
def test_damage_calls_for_a_concentration_saving_throw(
    target_rolls: list[int], kept: bool
) -> None:
    """9 damage makes the dc 10, against the target's +2: a roll of 8 keeps the spell, 7 ends it."""
    fight, log = new_fight([12, 6], target_rolls)
    attacker, target = fight.initiative
    concentration = HoldsConcentration(target)
    target.add_subscription(concentration)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    ended = [] if kept else ["ConcentrationEnd"]
    saving_throw = ["SavingThrowModifiers", "SavingThrowAdjudication", "SavingThrow"]
    assert log.kind_names() == (
        ["ConcentrationStart"] + base.test.building.HIT_EVENTS + saving_throw + ended
    )
    assert (concentration in target.subscriptions) is kept


# Bludgeoning 1d4 + 20, with +5 to hit: enough damage to raise the concentration dc above 10
HEAVY_CLUB = base.lib.attacks.Weapon(
    "heavy club", True, 5, [base.lib.damage.DamagePart("bludgeoning", 1, 4, 20)]
)


@pytest.mark.parametrize(
    ("target_rolls", "kept"),
    # dc 12 against +2: 10 + 2 meets it, and 9 + 2, which would meet the minimum dc 10, doesn't
    [([10], True), ([9], False)],
)
def test_damage_over_20_makes_the_concentration_saving_throw_harder(
    target_rolls: list[int], kept: bool
) -> None:
    """4 + 20 = 24 damage makes the dc half of it, 12, not the minimum 10. The target has 40 hit
    points, so it's still standing after the hit and only the saving throw decides."""
    core = base.test.building.new_core()
    attacker = base.test.building.new_unit(core, "attacker", [12, 4])
    target = base.test.building.new_unit(core, "target", target_rolls, 40)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    concentration = HoldsConcentration(target)
    target.add_subscription(concentration)
    attacker.attack(fight, target, HEAVY_CLUB)
    assert target.hit_points.current == 40 - 24
    assert (concentration in target.subscriptions) is kept


def test_damage_reduced_to_nothing_calls_for_no_concentration_saving_throw() -> None:
    fight, log = new_fight([12, 6], [])
    attacker, target = fight.initiative
    target.stats.defenses.immunities.add("slashing")
    target.add_subscription(HoldsConcentration(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Damage"


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class HearsTurnStartAsReaction(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A choice that hears every turn start on one unit's board and keeps it in heard, so a test
    can see the order choices on one board are put in."""

    is_choice = True

    board: base.lib.events.Board
    heard: list[base.lib.event_kinds.TurnStart] = dataclasses.field(
        default_factory=list, init=False
    )

    def start(self) -> None:
        self.listen(self.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def turn_start(self, event: base.lib.event_kinds.TurnStart) -> bool:
        """Keep the turn start, and go on listening."""
        self.heard.append(event)
        return True


def test_choices_in_one_event_go_in_initiative_order_from_whose_turn_it_is() -> None:
    """Three units' choices on one board, started out of order, are ordered by the controller of
    whose turn it is: that unit first, then the rest in initiative order."""
    core = base.test.building.new_core()
    first, second, third = [
        base.test.building.new_unit(core, name, []) for name in ("first", "second", "third")
    ]
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [first, second, third])
    for unit in (third, first, second):
        unit.add_subscription(HearsTurnStartAsReaction(unit, second.board))
    listenings = [
        listening
        for listening in second.board.listenings
        if isinstance(listening.subscription, HearsTurnStartAsReaction)
    ]
    fight.start_turn(second)
    ordered = core.order_chooser(base.lib.event_kinds.TurnStart(second), listenings)
    assert [listening.subscription.owner for listening in ordered] == [second, third, first]


def test_bless_adds_a_d4_to_a_blessed_attackers_roll() -> None:
    """9 + 5 = 14 misses armor class 15; Bless's d4 of 1 makes it 15, which hits."""
    fight, _ = new_fight([9, 1, 6], [])
    attacker, target = fight.initiative
    attacker.add_subscription(base.lib.effects.Bless(attacker, [attacker]))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 9


def test_bless_adds_a_d4_against_a_unit_that_joins_after_the_casting() -> None:
    """A unit joins after Bless is cast; the blessed attacker's 9 + 5 = 14 misses its armor class
    15 without Bless, and the d4 of 1 makes it 15, which hits."""
    fight, log = new_fight([9, 1, 6], [])
    attacker, _ = fight.initiative
    attacker.add_subscription(base.lib.effects.Bless(attacker, [attacker]))
    newcomer = base.test.building.new_unit(fight.core, "newcomer", [])
    fight.add_unit(newcomer, 1)
    attacker.attack(fight, newcomer, base.test.building.LONGSWORD)
    assert "UnitJoin" in log.kind_names(fight.board)
    assert fight.initiative[1] is newcomer
    assert newcomer.hit_points.current == 20 - 9


def test_bless_adds_nothing_to_an_attacker_it_didnt_bless() -> None:
    """The target blessed only itself, so the attacker's 9 + 5 = 14 still misses."""
    fight, log = new_fight([9], [])
    attacker, target = fight.initiative
    target.add_subscription(base.lib.effects.Bless(target, [target]))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"


def test_bless_adds_a_d4_to_a_blessed_creatures_saving_throw() -> None:
    """9 + 2 = 11 fails a dc 12 saving throw; Bless's d4 of 1 makes it 12, which succeeds."""
    fight, _ = new_fight([], [9, 1])
    _, target = fight.initiative
    target.add_subscription(base.lib.effects.Bless(target, [target]))
    saving_throw = target.saving_throw("dexterity", 12)
    assert saving_throw.is_success()


def test_starting_another_concentration_spell_ends_the_first_on_every_board() -> None:
    """The target blesses the attacker, then concentrates on another spell: Bless ends, and its
    listenings on both units' boards go with it."""
    fight, log = new_fight([], [])
    attacker, target = fight.initiative
    bless = base.lib.effects.Bless(target, [attacker])
    target.add_subscription(bless)
    target.add_subscription(HoldsConcentration(target))
    assert log.kind_names() == [
        "ConcentrationStart",
        "ConcentrationStart",
        "ConcentrationEnd",
    ]
    assert bless not in target.subscriptions
    assert not [
        listening
        for unit in (attacker, target)
        for listening in unit.board.listenings
        if listening.subscription is bless
    ]
