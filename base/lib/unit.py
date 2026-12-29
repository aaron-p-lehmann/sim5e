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
        """Attack target with weapon: gather the modifiers, roll, let rules change the roll, then
        deal the damage or miss.

        Arguments:
            fight: where the attack happens. Its rules settle the hit.
            target: who is attacked. Its armor class starts the gathering, and its board carries
                the attack's events and the damage, so its own rules (Shield) hear them.
            weapon: what the attack is made with. Its attack bonus starts the gathering, and its
                damage starts the damage's gathering, which rules (Sneak Attack) can add to.
        """
        roll = base.lib.dice.RollModifiers(weapon.attack_bonus, [], [], [])
        modifiers = base.lib.event_kinds.AttackModifiers(
            self, target, weapon, roll, target.stats.armor_class
        )
        if not self.may_go_on(target.board, modifiers):
            return
        self.publish(target.board, modifiers)
        die = self.dice.roll_d20(bool(roll.advantage), bool(roll.disadvantage))
        attack_bonus = roll.bonus + self.roll_bonus_dice(roll.bonus_dice)
        attack = base.lib.event_kinds.Attack(
            self, target, weapon, die, attack_bonus, modifiers.armor_class, fight.rules
        )
        self.publish(target.board, attack)
        if not attack.hits():
            miss = base.lib.event_kinds.Miss(self, target, weapon, fight.rules.is_fumble(die))
            self.publish(target.board, miss)
            return
        self.deal_damage(target, attack, weapon.damage, fight.rules.is_critical(die))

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
        """Make a saving throw: gather the modifiers, roll, let rules change the roll. Returns the
        saving throw, or None if it didn't happen because the nesting limit stopped it."""
        roll = base.lib.dice.RollModifiers(self.stats.saving_throw_bonuses[ability], [], [], [])
        modifiers = base.lib.event_kinds.SavingThrowModifiers(self, ability, dc, roll)
        if not self.may_go_on(self.board, modifiers):
            return None
        self.publish(self.board, modifiers)
        die = self.dice.roll_d20(bool(roll.advantage), bool(roll.disadvantage))
        bonus = roll.bonus + self.roll_bonus_dice(roll.bonus_dice)
        saving_throw = base.lib.event_kinds.SavingThrow(self, ability, dc, die, bonus)
        self.publish(self.board, saving_throw)
        return saving_throw
