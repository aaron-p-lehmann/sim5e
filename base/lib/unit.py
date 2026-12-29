"""Units: the creatures in a fight. A unit publishes what it does: its attacks, the damage it
deals, its saving throws (base/docs/design/events.md, section 2)."""

from __future__ import annotations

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
    """What a unit's data file gives it, for the prototype's small slice of the rules."""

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
class Unit(base.lib.events.Publisher, base.lib.events.Subscriber):
    """A creature: its stats, its hit points and reaction now, its own board, and the controller
    and dice it answers and rolls with. core is only for making its board."""

    core: dataclasses.InitVar[base.lib.events.EventCore]
    stats: UnitStats
    controller: base.lib.controller.Controller
    dice: base.lib.dice.Dice
    board: base.lib.events.Board = dataclasses.field(init=False)
    hit_points: HitPoints = dataclasses.field(init=False)
    reaction_available: bool = dataclasses.field(default=True, init=False)

    def __post_init__(self, core: base.lib.events.EventCore) -> None:
        self.board = core.new_board("unit", self.stats.name)
        self.hit_points = HitPoints(self.stats.hit_point_maximum, 0)

    def attack(
        self, fight: base.lib.fight.Fight, target: Unit, weapon: base.lib.attacks.Weapon
    ) -> None:
        """Attack target with weapon: gather the modifiers, roll, gather the changes made before the
        outcome, settle the result (which rules on a hit can replace), then deal the damage or
        miss.

        Arguments:
            fight: where the attack happens. Its rules settle the hit.
            target: who is attacked. Its armor class starts the gathering, and its board carries
                the attack's events and the damage, so its own rules (Shield) hear them.
            weapon: what the attack is made with. Its attack bonus starts the gathering, and its
                damage starts the damage's gathering, which rules (Sneak Attack) can add to.
        """
        gathering = base.lib.dice.RollModifiers(weapon.attack_bonus, [], [], [])
        modifiers = base.lib.event_kinds.AttackModifiers(
            self, target, weapon, fight.rules, gathering, target.stats.armor_class, []
        )
        if not self.may_go_on(target.board, modifiers):
            return
        self.publish(target.board, modifiers)
        die = self.dice.roll_d20(bool(gathering.advantage), bool(gathering.disadvantage))
        roll = base.lib.event_kinds.AttackRoll(
            modifiers,
            die,
            gathering.bonus + self.roll_bonus_dice(gathering.bonus_dice),
            modifiers.armor_class + sum(modifiers.armor_class_bonuses),
            [],
            [],
        )
        self.publish(target.board, roll)
        total = die + roll.bonus + self.roll_bonus_dice(roll.added_dice)
        first = base.lib.event_kinds.Attack(
            roll, total, roll.armor_class, fight.rules.hits(die, total, roll.armor_class), ""
        )
        roll.results.append(first)
        self.publish(target.board, first)
        attack = roll.results[-1]
        if attack.hits:
            self.deal_damage(target, attack, weapon.damage, fight.rules.is_critical(die))
        else:
            miss = base.lib.event_kinds.Miss(self, target, weapon, fight.rules.is_fumble(die))
            self.publish(target.board, miss)

    def replace_attack(
        self, attack: base.lib.event_kinds.Attack, armor_class_bonus: int, reason: str
    ) -> None:
        """Publish a replacement for one of this unit's attack results, settled against a raised
        armor class (Shield). The replacement is the newest result, so it's the one the attack
        goes on with.

        Arguments:
            attack: the result being replaced: the newest one for its roll.
            armor_class_bonus: what the rule adds to the armor class the result was settled on.
            reason: the rule making the replacement, so the log shows why the result changed.
        """
        armor_class = attack.armor_class + armor_class_bonus
        replacement = base.lib.event_kinds.Attack(
            attack.roll, attack.total, armor_class, attack.hits_against(armor_class), reason
        )
        attack.roll.results.append(replacement)
        self.publish(attack.roll.modifiers.target.board, replacement)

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
                attack's weapon, or see who attacked.
            parts: the damage's parts, each one type's dice and flat amount. The gathering starts
                from a copy, so rules can add to it without changing the weapon's own damage.
            critical: whether the damage's dice are rolled twice, as on a critical hit.
        """
        changes = base.lib.damage.DamageChanges({}, [])
        modifiers = base.lib.event_kinds.DamageModifiers(
            self, target, cause, critical, list(parts), changes
        )
        if not self.may_go_on(target.board, modifiers):
            return
        self.publish(target.board, modifiers)
        settled = base.lib.damage.settle(
            modifiers.parts, modifiers.changes, target.stats.defenses, critical, self.dice
        )
        damage = base.lib.event_kinds.Damage(self, target, cause, settled)
        target.hit_points.lose(damage.total())
        self.publish(target.board, damage)

    def roll_bonus_dice(self, sizes: list[int]) -> int:
        """The total of one die of each of these sizes, rolled after the d20 (Bless's d4)."""
        return sum(self.dice.roll(sides) for sides in sizes)

    def saving_throw(self, ability: str, dc: int) -> base.lib.event_kinds.SavingThrow | None:
        """Make a saving throw: gather the modifiers, roll, gather the changes made before the
        outcome, then settle the result, which rules on a failure can replace. Returns the newest
        result, or None if the saving throw didn't happen because the nesting limit stopped it."""
        gathering = base.lib.dice.RollModifiers(
            self.stats.saving_throw_bonuses[ability], [], [], []
        )
        modifiers = base.lib.event_kinds.SavingThrowModifiers(self, ability, dc, gathering)
        if not self.may_go_on(self.board, modifiers):
            return None
        self.publish(self.board, modifiers)
        die = self.dice.roll_d20(bool(gathering.advantage), bool(gathering.disadvantage))
        roll = base.lib.event_kinds.SavingThrowRoll(
            modifiers, die, gathering.bonus + self.roll_bonus_dice(gathering.bonus_dice), [], []
        )
        self.publish(self.board, roll)
        total = die + roll.bonus + self.roll_bonus_dice(roll.added_dice)
        first = base.lib.event_kinds.SavingThrow(roll, total, total >= dc, "")
        roll.results.append(first)
        self.publish(self.board, first)
        return roll.results[-1]

    def replace_saving_throw(
        self, saving_throw: base.lib.event_kinds.SavingThrow, succeeded: bool, reason: str
    ) -> None:
        """Publish a replacement for one of this unit's saving throw results, with the outcome a
        rule sets (Legendary Resistance turns a failure into a success). The replacement is the
        newest result, so it's the one the saving throw returns.

        Arguments:
            saving_throw: the result being replaced: the newest one for its roll.
            succeeded: the outcome the rule sets.
            reason: the rule making the replacement, so the log shows why the result changed.
        """
        replacement = base.lib.event_kinds.SavingThrow(
            saving_throw.roll, saving_throw.total, succeeded, reason
        )
        saving_throw.roll.results.append(replacement)
        self.publish(self.board, replacement)
