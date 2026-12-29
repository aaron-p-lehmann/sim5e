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
        """Attack target with to_hit_attack: gather the attack's modifiers on this unit's board
        and the defense's on the target's, and roll. A die in the critical range is a critical hit
        unless a rule hearing CriticalHit says otherwise; any other die is adjudicated on this
        unit's board and then the target's. Then publish the outcome once, and deal the damage or
        publish the miss.

        Arguments:
            fight: where the attack happens. Its rules settle the hit.
            target: who is attacked. Its armor class starts the adjudication, and its board
                carries the defense's modifiers, the adjudication, the outcome, the miss and the
                damage, so its own rules (Dodge, Shield, Riposte) hear them.
            to_hit_attack: what the attack is made with. Its attack bonus starts the gathering,
                and its damage starts the damage's gathering, which rules (Sneak Attack) can add
                to.
        """
        defense = self.gather_attack_modifiers(target, to_hit_attack, fight.rules)
        modifiers = defense.attack
        roll = base.lib.dice.RollModifiers.gathered(modifiers.roll)
        die = roll.roll_d20(self.dice)
        if fight.rules.is_critical_die(die) and self.is_confirmed_critical(defense, roll, die):
            critical, hits = True, True
        else:
            critical, hits = False, self.adjudicate(defense, roll, die)
        attack = base.lib.event_kinds.Attack(modifiers, defense, roll, die, hits, critical)
        target.board.publish(attack)
        if attack.hits:
            self.deal_damage(target, attack, to_hit_attack.damage, critical)
        else:
            miss = base.lib.event_kinds.Miss(attack)
            self.board.publish(miss)
            target.board.publish(miss)

    def gather_attack_modifiers(
        self,
        target: Unit,
        to_hit_attack: base.lib.attacks.ToHitAttack,
        rules: base.lib.attacks.AttackRules,
    ) -> base.lib.event_kinds.DefenseModifiers:
        """Gather an attack roll's modifiers before its die is rolled: the attack side's on this
        unit's board, then the defense side's on the target's. Returns the defense's event, which
        holds the attack's.

        Arguments:
            target: who is attacked. Its board carries the defense's modifiers.
            to_hit_attack: what the attack is made with. Its attack bonus starts the gathering.
            rules: the fight's attack rules, which the events carry so rules can read them.
        """
        gathering = base.lib.dice.RollGathering([to_hit_attack.attack_bonus], [], [])
        modifiers = base.lib.event_kinds.AttackModifiers(
            self, target, to_hit_attack, rules, gathering
        )
        self.board.publish(modifiers)
        defense = base.lib.event_kinds.DefenseModifiers(modifiers, [])
        target.board.publish(defense)
        return defense

    def is_confirmed_critical(
        self,
        defense: base.lib.event_kinds.DefenseModifiers,
        roll: base.lib.dice.RollModifiers,
        die: int,
    ) -> bool:
        """Say on this unit's board that the die is in the critical range, and return whether it
        stands as a critical hit: true unless a rule hearing it says otherwise.

        Arguments:
            defense: the defense's modifiers, which hold the attack's.
            roll: the roll's modifiers, fixed, so a rule can roll again with the same ones.
            die: the d20 as it came up.
        """
        critical_hit = base.lib.event_kinds.CriticalHit(defense.attack, defense, roll, die, [])
        self.board.publish(critical_hit)
        return critical_hit.is_confirmed()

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
            cause: the event that dealt it, such as the Attack. Rules check it: Uncanny Dodge
                halves only an attack's damage, and later rules can tell melee from ranged by the
                attack's to_hit_attack, or see who attacked.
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
        """Make a saving throw: gather the modifiers, roll, adjudicate, then publish the outcome,
        which rules on a failure can turn into a success. Returns the outcome; is_success() on it
        says whether the throw stands as a success."""
        gathering = base.lib.dice.RollGathering(
            [self.stats.saving_throw_bonuses[ability]], [], []
        )
        modifiers = base.lib.event_kinds.SavingThrowModifiers(self, ability, dc, gathering)
        self.board.publish(modifiers)
        roll = base.lib.dice.RollModifiers.gathered(gathering)
        die = roll.roll_d20(self.dice)
        adjudication = base.lib.event_kinds.SavingThrowAdjudication(modifiers, die, roll, [])
        self.board.publish(adjudication)
        saving_throw = base.lib.event_kinds.SavingThrow(
            adjudication, adjudication.total(), adjudication.total() >= dc, []
        )
        self.board.publish(saving_throw)
        return saving_throw
