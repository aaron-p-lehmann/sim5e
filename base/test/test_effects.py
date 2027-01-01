"""Component tests of base/lib/effects.py: a unit's reaction and concentration on real attacks
and saving throws, with scripted dice. The options and the spells are test-only stand-ins, named
for what they do (most are in base/test/stand_ins.py, which the timing tool uses too)."""

import dataclasses

import pytest

import base.lib.attacks
import base.lib.damage
import base.lib.effects
import base.lib.event_kinds
import base.lib.fight
import base.lib.movement
import base.lib.room
import base.lib.unit
import base.test.building
import base.test.stand_ins

pytestmark = [pytest.mark.effects]


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ListensOnTargetsBoards(base.lib.effects.Concentration):
    """A concentration spell, like Bless, that listens on other units' boards while it lasts.

    Fields:
        targets: the units whose boards it listens on.
    """

    spell = "listens on targets' boards"

    targets: list[base.lib.unit.Unit]

    def start_spell(self) -> None:
        for target in self.targets:
            self.listen(target.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)

    def attack_modifiers(  # pylint: disable=unused-argument
        self, event: base.lib.event_kinds.AttackModifiers
    ) -> bool:
        """Do nothing, and go on listening."""
        return True


def give_reaction(
    unit: base.lib.unit.Unit, *options: base.lib.effects.ReactionOption
) -> base.lib.effects.Reaction:
    """Give unit a reaction with these options, and return it so a test can ask if it's ready."""
    reaction = base.lib.effects.Reaction(unit, list(options))
    unit.add_subscription(reaction)
    return reaction


def test_using_an_option_spends_the_reaction_until_its_owners_turn() -> None:
    """12 + 5 = 17 hits armor class 15, and the raise makes it 20, a miss. The second attack's
    12 + 5 = 17 meets plain 15 with the reaction spent, so 6 + 3 lands. Once the owner's turn
    starts, the reaction is back, and the third attack is turned into a miss again."""
    fight, log = base.test.building.new_fight((12, 12, 6, 12), ())
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.test.stand_ins.RaisesArmorClassAsReaction())
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"
    assert not reaction.is_ready()
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 9
    fight.start_turn(target)
    assert reaction.is_ready()
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Miss"


@pytest.mark.parametrize(
    "attacker_rolls",
    # A miss already; a critical hit; 18 + 5 = 23, which beats the raised 20
    [(3,), (20, 6, 2), (18, 6)],
)
def test_an_option_that_does_not_act_keeps_the_reaction(attacker_rolls: tuple[int, ...]) -> None:
    """An attack that misses anyway, or that the raise can't stop, leaves the reaction unused."""
    fight, _ = base.test.building.new_fight(attacker_rolls, ())
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.test.stand_ins.RaisesArmorClassAsReaction())
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert reaction.is_ready()


def test_an_option_ignores_its_owners_own_attacks() -> None:
    """The owner's attack is adjudicated on its own board too, but the option only guards its
    owner: 12 + 5 = 17 still hits armor class 15."""
    fight, _ = base.test.building.new_fight((12, 6), ())
    attacker, target = fight.initiative
    reaction = give_reaction(attacker, base.test.stand_ins.RaisesArmorClassAsReaction())
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert reaction.is_ready()
    assert target.hit_points.current == 20 - 9


def test_an_option_whose_setting_says_no_keeps_the_reaction() -> None:
    fight, _ = base.test.building.new_fight((12, 7), ())
    attacker, target = fight.initiative
    reaction = give_reaction(target, base.test.stand_ins.HalvesAttackAsReaction(False))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10
    assert reaction.is_ready()


def test_raising_armor_class_spends_the_reaction_halving_would_need() -> None:
    """The first attack is turned into a miss; the second, 18 + 5 = 23, hits and isn't halved."""
    fight, _ = base.test.building.new_fight((12, 18, 7), ())
    attacker, target = fight.initiative
    give_reaction(
        target,
        base.test.stand_ins.RaisesArmorClassAsReaction(),
        base.test.stand_ins.HalvesAttackAsReaction(True),
    )
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10


def test_halving_spends_the_reaction_raising_armor_class_would_need() -> None:
    """18 + 5 = 23 hits, and raising the armor class can't stop it, so its 7 + 3 is halved to 5.
    The second attack's 12 + 5 = 17 is one the raise would turn into a miss, but the reaction is
    spent, so its 10 lands whole."""
    fight, _ = base.test.building.new_fight((18, 7, 12, 7), ())
    attacker, target = fight.initiative
    reaction = give_reaction(
        target,
        base.test.stand_ins.RaisesArmorClassAsReaction(),
        base.test.stand_ins.HalvesAttackAsReaction(True),
    )
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 5 - 10
    assert not reaction.is_ready()


@pytest.mark.parametrize(
    ("target_rolls", "kept"),
    # dc 10 against +2: 8 + 2 meets it, 7 + 2 doesn't
    [((8,), True), ((7,), False)],
)
def test_damage_calls_for_a_concentration_saving_throw(
    target_rolls: tuple[int, ...], kept: bool
) -> None:
    """9 damage makes the dc 10, against the target's +2: a roll of 8 keeps the spell, 7 ends it."""
    fight, log = base.test.building.new_fight((12, 6), target_rolls)
    attacker, target = fight.initiative
    concentration = base.test.stand_ins.HoldsConcentration(target)
    target.add_subscription(concentration)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    ended = [] if kept else ["ConcentrationEnd"]
    saving_throw = [
        "SavingThrowModifiers",
        "AttackCheckOrSave",
        "SavingThrowAdjudication",
        "SavingThrow",
    ]
    assert log.kind_names() == (
        ["ConcentrationStart"] + base.test.building.HIT_EVENTS + saving_throw + ended
    )
    assert (concentration in target.subscriptions) is kept


# Bludgeoning 1d4 + 20, with +5 to hit: enough damage to raise the concentration dc above 10
HEAVY_CLUB = base.lib.attacks.ToHitAttack(
    "heavy club", True, 5, [base.lib.damage.DamagePart("bludgeoning", 1, 4, 20)]
)


@pytest.mark.parametrize(
    ("target_rolls", "kept"),
    # dc 12 against +2: 10 + 2 meets it, and 9 + 2, which would meet the minimum dc 10, doesn't
    [((10,), True), ((9,), False)],
)
def test_damage_over_20_makes_the_concentration_saving_throw_harder(
    target_rolls: tuple[int, ...], kept: bool
) -> None:
    """4 + 20 = 24 damage makes the dc half of it, 12, not the minimum 10. The target has 40 hit
    points, so it's still standing after the hit and only the saving throw decides."""
    core = base.test.building.new_core()
    attacker = base.test.building.new_unit(core, "attacker", (12, 4))
    target = base.test.building.new_unit(core, "target", target_rolls, 40)
    fight = base.lib.fight.Fight(
        core, base.test.building.BOOK_RULES, [attacker, target], base.test.building.new_room(core)
    )
    concentration = base.test.stand_ins.HoldsConcentration(target)
    target.add_subscription(concentration)
    attacker.attack(fight, target, HEAVY_CLUB)
    assert target.hit_points.current == 40 - 24
    assert (concentration in target.subscriptions) is kept


def test_damage_reduced_to_nothing_calls_for_no_concentration_saving_throw() -> None:
    """Damage worked out to 0 makes no concentration saving throw."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    attacker = base.test.building.new_unit(core, "attacker", (12, 6))
    immune = base.lib.damage.Defenses(frozenset(), frozenset(), frozenset({"slashing"}))
    target = base.test.building.new_unit(core, "target", (), defenses=immune)
    fight = base.lib.fight.Fight(
        core, base.test.building.BOOK_RULES, [attacker, target], base.test.building.new_room(core)
    )
    target.add_subscription(base.test.stand_ins.HoldsConcentration(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Damage"


def test_starting_another_concentration_spell_ends_the_first_on_every_board() -> None:
    """The target concentrates on a spell that listens on the attacker's board, then on another
    spell: the first ends, and its listenings on both units' boards go with it."""
    fight, log = base.test.building.new_fight((), ())
    attacker, target = fight.initiative
    first = ListensOnTargetsBoards(target, [attacker, target])
    target.add_subscription(first)
    target.add_subscription(base.test.stand_ins.HoldsConcentration(target))
    assert log.kind_names() == [
        "ConcentrationStart",
        "ConcentrationStart",
        "ConcentrationEnd",
    ]
    assert first not in target.subscriptions
    assert not [
        listening
        for unit in (attacker, target)
        for listening in unit.board.listenings
        if listening.subscription is first
    ]


def test_has_reaction_means_a_reaction_not_yet_used() -> None:
    """A unit with no Reaction has none; one with an unused option has one; once the option uses
    it, it has none until its turn starts."""
    fight, _ = base.test.building.new_fight(())
    target = fight.initiative[1]
    assert not base.lib.effects.has_reaction(target)
    reaction = base.lib.effects.Reaction(target, [base.test.stand_ins.RaisesArmorClassAsReaction()])
    target.add_subscription(reaction)
    assert base.lib.effects.has_reaction(target)
    reaction.spend_if(True)
    assert not base.lib.effects.has_reaction(target)


def new_watched_move() -> tuple[
    base.lib.fight.Fight, base.lib.unit.Unit, base.lib.unit.Unit, base.test.building.TestRecorder
]:
    """A fight in a room: a fighter at (1, 0) and a goblin at (0, 0) with an opportunity attack
    and dice for one hit (a 15 and a 6 for damage), the fighter with 30 feet to move."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    room = base.test.building.new_room(core)
    fighter = base.test.building.new_unit(core, "fighter", ())
    goblin = base.test.building.new_unit(core, "goblin", (15, 6), side="monsters")
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [fighter, goblin], room)
    room.place(fighter, (1, 0, 0), base.lib.room.Facing.ALONG)
    room.place(goblin, (0, 0, 0), base.lib.room.Facing.ALONG)
    option = base.lib.effects.OpportunityAttack(fight, room)
    goblin.add_subscription(base.lib.effects.Reaction(goblin, [option]))
    fighter.movement = base.lib.movement.Movement(30)
    return fight, fighter, goblin, log


def test_opportunity_attack_hits_a_mover_leaving_reach_and_spends_the_reaction() -> None:
    """The fighter steps from (1, 0) to (2, 0), out of the goblin's reach: the goblin attacks
    while the fighter is still at (1, 0), and has no reaction left."""
    fight, fighter, goblin, log = new_watched_move()
    fighter.move(fight.room, [(2, 0, 0)], True)
    names = log.kind_names()
    assert names.index("LeavingCube") < names.index("AttackModifiers") < names.index(
        "EnteringCube"
    )
    assert fighter.hit_points.current == 11
    assert not base.lib.effects.has_reaction(goblin)


@pytest.mark.parametrize(
    ("end", "willing"),
    [((1, 1, 0), True), ((2, 0, 0), False)],
)
def test_opportunity_attack_not_drawn_staying_in_reach_or_moved_unwillingly(
    end: base.lib.room.Cube, willing: bool
) -> None:
    """A step that stays in the goblin's reach, or a move the fighter didn't choose, draws
    nothing."""
    fight, fighter, goblin, log = new_watched_move()
    fighter.move(fight.room, [end], willing)
    assert "AttackModifiers" not in log.kind_names()
    assert base.lib.effects.has_reaction(goblin)


def test_opportunity_attack_not_drawn_by_an_ally() -> None:
    fight, fighter, goblin, log = new_watched_move()
    ally = base.test.building.new_unit(fight.core, "ally", (), side="monsters")
    fight.room.place(ally, (1, 1, 0), base.lib.room.Facing.ALONG)
    ally.movement = base.lib.movement.Movement(30)
    ally.move(fight.room, [(2, 2, 0)], True)
    assert "AttackModifiers" not in log.kind_names()
    assert fighter.has_hit_points() and base.lib.effects.has_reaction(goblin)


def test_opportunity_attack_not_made_by_a_unit_without_hit_points() -> None:
    fight, fighter, goblin, log = new_watched_move()
    goblin.hit_points.lose(20)
    fighter.move(fight.room, [(2, 0, 0)], True)
    assert "AttackModifiers" not in log.kind_names()
