"""Units: the creatures in a fight. A unit publishes what it does: its attacks, the damage it
deals, its saving throws (base/docs/design/events.md, section 2)."""

import dataclasses
import typing

import base.lib.attacks
import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.event_kinds
import base.lib.events

if typing.TYPE_CHECKING:
    import base.lib.fight


@dataclasses.dataclass(frozen=True)
class UnitStats:
    """What a unit's data file will give it, for the slice of the rules the core has so far."""

    name: str
    hit_point_maximum: int
    armor_class: int
    saving_throw_bonuses: dict[str, int]
    defenses: base.lib.damage.Defenses


@dataclasses.dataclass(slots=True)
class HitPoints:
    """A unit's hit points now, and its temporary hit points, which go first."""

    current: int
    temporary: int

    def lose(self, amount: int) -> None:
        """Take amount off, temporary hit points first, and hit points not below 0."""
        from_temporary = min(self.temporary, amount)
        self.temporary -= from_temporary
        self.current = max(0, self.current - (amount - from_temporary))


@dataclasses.dataclass(slots=True, eq=False)
class Unit(base.lib.events.Subscriber):
    """A creature: its stats, its hit points now, its own board, and the controller
    and dice it answers and rolls with. core is only for making its board."""

    core: dataclasses.InitVar[base.lib.events.EventCore]
    stats: UnitStats
    controller: base.lib.controller.Controller
    dice: base.lib.dice.Dice
    board: base.lib.events.Board = dataclasses.field(init=False)
    hit_points: HitPoints = dataclasses.field(init=False)

    def __post_init__(self, core: base.lib.events.EventCore) -> None:
        self.board = core.new_board("unit", self.stats.name)
        self.hit_points = HitPoints(self.stats.hit_point_maximum, 0)

    def attack(
        self,
        fight: base.lib.fight.Fight,
        target: Unit,
        to_hit_attack: base.lib.attacks.ToHitAttack,
    ) -> None:
        """Attack target with to_hit_attack, in these steps:

        1. Gather the attack's modifiers on this unit's board, and the defense's on the
           target's.
        2. Roll the d20s the modifiers call for, give this unit's rules a chance at them and
           choose one, then give the target's rules a chance at that die.
        3. Settle the outcome from the die: a 1 misses, a die in the critical range is a critical
           hit, and any other die is adjudicated.
        4. Publish the outcome: a hit as a PotentialHit, a miss as a Miss (after a Fumble, on a
           1). While a rule hearing the PotentialHit asks for a reroll, roll one d20, give
           this unit's rules a chance at it and the first die and take the lower, then give the
           target's rules a chance at that die, and settle and publish again.
        5. Deal the damage if it hit, doubling its dice on a critical hit.

        Arguments:
            fight: where the attack happens. Its rules settle the hit.
            target: who is attacked. Its armor class starts the adjudication, and its board
                carries the defense's modifiers, the outcome, the miss and the damage, so its own
                rules (Dodge, Shield, Riposte) hear them.
            to_hit_attack: what the attack is made with. Its attack bonus starts the gathering,
                and its damage starts the damage's gathering, which rules (Sneak Attack) can add
                to.
        """
        modifiers = self.gather_attack_modifiers(target, to_hit_attack, fight.rules)
        defense = self.gather_defense_modifiers(modifiers)
        roll = base.lib.dice.RollModifiers.gathered(modifiers.roll)
        die = roll.chosen(self.publish_attack_dice(roll, roll.roll_d20s(self.dice)))
        die = self.offer_attack_die(target, roll, die)
        potential_hit = self.settle_attack(defense, roll, die)
        self.publish_attack_outcome(potential_hit)
        while potential_hit.is_rerolled():
            d20s = [potential_hit.die, self.dice.roll(20)]
            die = min(self.publish_attack_dice(roll, d20s))
            die = self.offer_attack_die(target, roll, die)
            potential_hit = self.settle_attack(defense, roll, die)
            self.publish_attack_outcome(potential_hit)
        if potential_hit.is_hit():
            critical = potential_hit.is_critical()
            self.deal_damage(target, potential_hit, to_hit_attack.damage, critical)

    def gather_attack_modifiers(
        self,
        target: Unit,
        to_hit_attack: base.lib.attacks.ToHitAttack,
        rules: base.lib.attacks.AttackRules,
    ) -> base.lib.event_kinds.AttackModifiers:
        """Gather the attack side of an attack roll's modifiers on this unit's board, before its
        die is rolled: its bonuses, advantage and disadvantage, and its critical range. Returns
        the event, whose lists hold what rules gathered.

        Arguments:
            target: who is attacked.
            to_hit_attack: what the attack is made with. Its attack bonus starts the gathering.
            rules: the fight's attack rules, which the events carry so rules can read them.
        """
        gathering = base.lib.dice.RollGathering([to_hit_attack.attack_bonus], [], [])
        modifiers = base.lib.event_kinds.AttackModifiers(
            self, target, to_hit_attack, rules, gathering, [base.lib.attacks.CRITICAL_FROM]
        )
        self.board.publish(modifiers)
        return modifiers

    def gather_defense_modifiers(
        self, modifiers: base.lib.event_kinds.AttackModifiers
    ) -> base.lib.event_kinds.DefenseModifiers:
        """Gather the defense side of an attack roll's modifiers on the target's board, before
        its die is rolled: its armor class bonuses (cover), and advantage or disadvantage it gives
        the attack (Dodge). Returns the event, whose lists hold what rules gathered."""
        defense = base.lib.event_kinds.DefenseModifiers(modifiers, [])
        modifiers.target.board.publish(defense)
        return defense

    def publish_attack_dice(
        self, roll: base.lib.dice.RollModifiers, d20s: list[int]
    ) -> list[int]:
        """Publish an attack's d20s on this unit's board, where its rules (Lucky) can change
        them, and return them as the rules left them, for this unit to choose from.

        Arguments:
            roll: the roll's modifiers, fixed.
            d20s: the d20s as they came up: the one or two the modifiers call for, or a reroll's
                die with the first die, of which the lower is used.
        """
        rolled = base.lib.event_kinds.AttackCheckOrSave(
            self, base.lib.dice.D20RollKind.ATTACK_ROLL, roll, d20s
        )
        self.board.publish(rolled)
        return rolled.dice

    def offer_attack_die(self, target: Unit, roll: base.lib.dice.RollModifiers, die: int) -> int:
        """Publish the die this unit chose on the target's board, where its rules (Lucky) can
        change it, then return the die the attack is settled from: the lowest value there, since
        every rule on that board is on the target's side.

        Arguments:
            target: who is attacked.
            roll: the roll's modifiers, fixed.
            die: the die this unit chose.
        """
        chosen = base.lib.event_kinds.AttackCheckOrSave(
            self, base.lib.dice.D20RollKind.ATTACK_ROLL, roll, [die]
        )
        target.board.publish(chosen)
        return min(chosen.dice)

    def settle_attack(
        self,
        defense: base.lib.event_kinds.DefenseModifiers,
        roll: base.lib.dice.RollModifiers,
        die: int,
    ) -> base.lib.event_kinds.PotentialHit:
        """Settle an attack's outcome from its die: a 1 misses and a die in the critical range is
        a critical hit, with no adjudication, and any other die is adjudicated. Returns the
        outcome, not yet published.

        Arguments:
            defense: the defense's modifiers, which hold the attack's.
            roll: the roll's modifiers, fixed.
            die: the d20 to settle it from.
        """
        if die == 1:
            outcome = base.lib.event_kinds.HitOutcome.MISS
        elif die >= defense.attack.lowest_critical():
            outcome = base.lib.event_kinds.HitOutcome.CRITICAL_HIT
        elif self.adjudicate(defense, roll, die):
            outcome = base.lib.event_kinds.HitOutcome.HIT
        else:
            outcome = base.lib.event_kinds.HitOutcome.MISS
        return base.lib.event_kinds.PotentialHit(
            defense.attack, defense, roll, die, outcome, [], []
        )

    def publish_attack_outcome(self, potential_hit: base.lib.event_kinds.PotentialHit) -> None:
        """Publish an attack's outcome on this unit's board, then the target's: a hit as the
        PotentialHit itself, a miss as a Miss, after a Fumble on this unit's board if the die
        was a 1."""
        target = potential_hit.modifiers.target
        if potential_hit.is_hit():
            self.board.publish(potential_hit)
            target.board.publish(potential_hit)
        else:
            if potential_hit.die == 1:
                self.board.publish(base.lib.event_kinds.Fumble(potential_hit))
            miss = base.lib.event_kinds.Miss(potential_hit)
            self.board.publish(miss)
            target.board.publish(miss)

    def adjudicate(
        self,
        defense: base.lib.event_kinds.DefenseModifiers,
        roll: base.lib.dice.RollModifiers,
        die: int,
    ) -> bool:
        """Adjudicate the roll on this unit's board, then the target's, so a die this unit adds
        is in before the target's rules (Shield) decide. Returns whether it hits.

        Arguments:
            defense: the defense's modifiers, which hold the attack's. Its armor class bonuses
                start the adjudication's armor class.
            roll: the roll's modifiers, fixed. Its bonuses start the adjudication's total.
            die: the d20 as it came up.
        """
        target = defense.attack.target
        adjudication = base.lib.event_kinds.AttackAdjudication(
            defense.attack,
            defense,
            die,
            roll,
            target.stats.armor_class + sum(defense.armor_class_bonuses),
            [],
            [],
        )
        self.board.publish(adjudication)
        target.board.publish(adjudication)
        return adjudication.is_hit()

    def deal_damage(
        self,
        target: Unit,
        cause: base.lib.events.Event,
        parts: list[base.lib.damage.DamagePart],
        critical: bool,
    ) -> None:
        """Deal damage to target: gather the modifiers, work the damage out in the fixed order,
        take it off target's hit points, then tell target's board it happened.

        Arguments:
            target: who takes the damage. Its board carries both damage events, so its own rules
                (Uncanny Dodge, concentration) hear them, and its defenses come last in the order.
            cause: the event that dealt it, such as an attack's PotentialHit. Rules check it:
                Uncanny Dodge halves only an attack's damage, and later rules can tell melee from
                ranged by the attack's to_hit_attack, or see who attacked.
            parts: the damage's parts, each one type's dice and flat amount. The gathering starts
                from a copy, so rules can add to it without changing the weapon's own damage.
            critical: whether the damage's dice are rolled twice, as on a critical hit.
        """
        modifiers = base.lib.event_kinds.DamageModifiers(
            self, target, cause, critical, list(parts), {}, []
        )
        target.board.publish(modifiers)
        changes = base.lib.damage.DamageChangeCollection.gathered(
            modifiers.per_type_changes, modifiers.whole_hit_changes
        )
        settled = base.lib.damage.settle(
            modifiers.parts, changes, target.stats.defenses, critical, self.dice
        )
        damage = base.lib.event_kinds.Damage(self, target, cause, settled)
        target.hit_points.lose(damage.total())
        target.board.publish(damage)

    def saving_throw(self, ability: str, dc: int) -> base.lib.event_kinds.SavingThrow:
        """Make a saving throw: gather the modifiers, roll and give this unit's rules (Lucky) a
        chance at the dice, adjudicate, then publish the outcome, which rules on a failure can
        turn into a success. Returns the outcome; is_success() on it says whether the throw
        stands as a success."""
        gathering = base.lib.dice.RollGathering(
            [self.stats.saving_throw_bonuses[ability]], [], []
        )
        modifiers = base.lib.event_kinds.SavingThrowModifiers(self, ability, dc, gathering)
        self.board.publish(modifiers)
        roll = base.lib.dice.RollModifiers.gathered(gathering)
        rolled = base.lib.event_kinds.AttackCheckOrSave(
            self, base.lib.dice.D20RollKind.SAVING_THROW, roll, roll.roll_d20s(self.dice)
        )
        self.board.publish(rolled)
        die = roll.chosen(rolled.dice)
        adjudication = base.lib.event_kinds.SavingThrowAdjudication(modifiers, die, roll, [])
        self.board.publish(adjudication)
        saving_throw = base.lib.event_kinds.SavingThrow(
            adjudication, adjudication.total(), adjudication.total() >= dc, []
        )
        self.board.publish(saving_throw)
        return saving_throw
