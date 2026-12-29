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
        """Attack target with weapon: gather the modifiers on this unit's board, roll, adjudicate
        on this unit's board and then the target's, publish the outcome once, then deal the damage
        or miss.

        Arguments:
            fight: where the attack happens. Its rules settle the hit.
            target: who is attacked. Its armor class starts the adjudication, and its board
                carries the adjudication, the outcome and the damage, so its own rules (Shield)
                hear them.
            weapon: what the attack is made with. Its attack bonus starts the gathering, and its
                damage starts the damage's gathering, which rules (Sneak Attack) can add to.
        """
        gathering = base.lib.dice.RollModifiers(weapon.attack_bonus, [], [], [])
        modifiers = base.lib.event_kinds.AttackModifiers(
            self, target, weapon, fight.rules, gathering
        )
        self.publish(self.board, modifiers)
        die = self.dice.roll_d20(bool(gathering.advantage), bool(gathering.disadvantage))
        adjudication = base.lib.event_kinds.AttackAdjudication(
            modifiers,
            die,
            gathering.bonus + self.roll_bonus_dice(gathering.bonus_dice),
            target.stats.armor_class,
            [],
            [],
        )
        self.publish(self.board, adjudication)
        self.publish(target.board, adjudication)
        attack = base.lib.event_kinds.Attack(
            adjudication,
            adjudication.total(),
            adjudication.total_armor_class(),
            adjudication.is_hit(),
        )
        self.publish(target.board, attack)
        if attack.hits:
            self.deal_damage(target, attack, weapon.damage, fight.rules.is_critical(die))
        else:
            miss = base.lib.event_kinds.Miss(self, target, weapon, fight.rules.is_fumble(die))
            self.publish(target.board, miss)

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

    def saving_throw(self, ability: str, dc: int) -> base.lib.event_kinds.SavingThrow:
        """Make a saving throw: gather the modifiers, roll, adjudicate, then publish the outcome,
        which rules on a failure can turn into a success. Returns the outcome; is_success() on it
        says whether the throw stands as a success."""
        gathering = base.lib.dice.RollModifiers(
            self.stats.saving_throw_bonuses[ability], [], [], []
        )
        modifiers = base.lib.event_kinds.SavingThrowModifiers(self, ability, dc, gathering)
        self.publish(self.board, modifiers)
        die = self.dice.roll_d20(bool(gathering.advantage), bool(gathering.disadvantage))
        adjudication = base.lib.event_kinds.SavingThrowAdjudication(
            modifiers, die, gathering.bonus + self.roll_bonus_dice(gathering.bonus_dice), []
        )
        self.publish(self.board, adjudication)
        saving_throw = base.lib.event_kinds.SavingThrow(
            adjudication, adjudication.total(), adjudication.total() >= dc, []
        )
        self.publish(self.board, saving_throw)
        return saving_throw
