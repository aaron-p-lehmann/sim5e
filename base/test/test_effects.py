"""Component tests of base/lib/effects.py: a unit's reaction and concentration on real attacks
and saving throws, with scripted dice. The options and the spell are test-only stand-ins, named
for what they do."""

import dataclasses

import pytest

import base.lib.attacks
import base.lib.damage
import base.lib.effects
import base.lib.event_kinds
import base.lib.fight
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.effects]

# How much RaisesArmorClassAsReaction raises its owner's armor class, as Shield does
ARMOR_CLASS_RAISE = 5


@dataclasses.dataclass(frozen=True, slots=True)
class RaisesArmorClassAsReaction(base.lib.effects.ReactionOption):
    """An option like Shield, for the one attack it's used on: when an attack against its owner
    would hit, and raising the owner's armor class by 5 would make it miss, it does so with the
    reaction."""

    def offer(self, reaction: base.lib.effects.Reaction) -> None:
        reaction.offer(base.lib.event_kinds.AttackAdjudication, self.attack_adjudication)

    def attack_adjudication(
        self, owner: base.lib.unit.Unit, event: base.lib.event_kinds.AttackAdjudication
    ) -> bool:
        """Raise the armor class if the attack is against the owner, hits as things stand, and
        would miss with the raise. Returns whether the reaction was used."""
        raised = event.total_armor_class() + ARMOR_CLASS_RAISE
        used = (
            event.modifiers.target is owner
            and event.is_hit()
            and not event.modifiers.rules.hits(event.die, event.total(), raised)
        )
        if used:
            event.armor_class_bonuses.append(ARMOR_CLASS_RAISE)
        return used


@dataclasses.dataclass(frozen=True, slots=True)
class HalvesAttackAsReaction(base.lib.effects.ReactionOption):
    """An option like Uncanny Dodge: it halves an attack's damage to its owner with the reaction.

    Fields:
        should_use: whether to use it, as an option's data-file setting would say.
    """

    should_use: bool

    def offer(self, reaction: base.lib.effects.Reaction) -> None:
        reaction.offer(base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(
        self, owner: base.lib.unit.Unit, event: base.lib.event_kinds.DamageModifiers
    ) -> bool:
        """Halve an attack's damage to the owner if should_use says to. Returns whether the
        reaction was used."""
        used = (
            isinstance(event.cause, base.lib.event_kinds.Attack)
            and event.target is owner
            and self.should_use
        )
        if used:
            event.changes.whole_hit.append(base.lib.damage.Multiply("halved", 0.5))
        return used


class HoldsConcentration(base.lib.effects.Concentration):
    """A concentration spell with nothing of its own, so a test sees concentration alone."""

    spell = "holds concentration"

    def start_spell(self) -> None:
        """Nothing to listen for beyond what ends it."""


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


def test_using_an_option_spends_the_reaction_until_its_owners_turn() -> None:
    """12 + 5 = 17 hits armor class 15, and the raise makes it 20, a miss. The second attack's
    12 + 5 = 17 meets plain 15 with the reaction spent, so 6 + 3 lands. Once the owner's turn
    starts, the reaction is back, and the third attack is turned into a miss again."""
    fight, log = new_fight([12, 12, 6, 12], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, RaisesArmorClassAsReaction())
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
    [[3], [20, 6, 2], [18, 6]],
)
def test_an_option_that_does_not_act_keeps_the_reaction(attacker_rolls: list[int]) -> None:
    """An attack that misses anyway, or that the raise can't stop, leaves the reaction unused."""
    fight, _ = new_fight(attacker_rolls, [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, RaisesArmorClassAsReaction())
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert reaction.is_ready()


def test_an_option_ignores_its_owners_own_attacks() -> None:
    """The owner's attack is adjudicated on its own board too, but the option only guards its
    owner: 12 + 5 = 17 still hits armor class 15."""
    fight, _ = new_fight([12, 6], [])
    attacker, target = fight.initiative
    reaction = give_reaction(attacker, RaisesArmorClassAsReaction())
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert reaction.is_ready()
    assert target.hit_points.current == 20 - 9


def test_an_option_whose_setting_says_no_keeps_the_reaction() -> None:
    fight, _ = new_fight([12, 7], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, HalvesAttackAsReaction(False))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10
    assert reaction.is_ready()


def test_raising_armor_class_spends_the_reaction_halving_would_need() -> None:
    """The first attack is turned into a miss; the second, 18 + 5 = 23, hits and isn't halved."""
    fight, _ = new_fight([12, 18, 7], [])
    attacker, target = fight.initiative
    give_reaction(target, RaisesArmorClassAsReaction(), HalvesAttackAsReaction(True))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert target.hit_points.current == 20 - 10


def test_halving_spends_the_reaction_raising_armor_class_would_need() -> None:
    """18 + 5 = 23 hits, and raising the armor class can't stop it, so its 7 + 3 is halved to 5.
    The second attack's 12 + 5 = 17 is one the raise would turn into a miss, but the reaction is
    spent, so its 10 lands whole."""
    fight, _ = new_fight([18, 7, 12, 7], [])
    attacker, target = fight.initiative
    reaction = give_reaction(target, RaisesArmorClassAsReaction(), HalvesAttackAsReaction(True))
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
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    attacker = base.test.building.new_unit(core, "attacker", [12, 6])
    immune = base.lib.damage.Defenses(frozenset(), frozenset(), frozenset({"slashing"}))
    target = base.test.building.new_unit(core, "target", [], defenses=immune)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    target.add_subscription(HoldsConcentration(target))
    attacker.attack(fight, target, base.test.building.LONGSWORD)
    assert log.kind_names()[-1] == "Damage"


def test_starting_another_concentration_spell_ends_the_first_on_every_board() -> None:
    """The target concentrates on a spell that listens on the attacker's board, then on another
    spell: the first ends, and its listenings on both units' boards go with it."""
    fight, log = new_fight([], [])
    attacker, target = fight.initiative
    first = ListensOnTargetsBoards(target, [attacker, target])
    target.add_subscription(first)
    target.add_subscription(HoldsConcentration(target))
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
