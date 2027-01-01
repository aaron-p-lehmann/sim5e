"""Units: the creatures in a fight. A unit publishes what it does: its attacks, the damage it
deals, its saving throws, its moving (base/docs/design/events.md, section 2)."""

import dataclasses
import typing

import base.lib.attacks
import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.event_kinds
import base.lib.events
import base.lib.movement

# fight.py and room.py import this module for their units, so importing them here at run time
# would be a cycle. A unit only names them in type hints and calls their methods, so mypy alone
# needs the imports.
if typing.TYPE_CHECKING:
    import base.lib.fight
    import base.lib.room


@dataclasses.dataclass(frozen=True)
class RoomStats:
    """What a room needs to know of a unit, from its data file.

    Fields:
        body: the box of cubes it takes up.
        speeds: how far it can move in a turn, in feet, by kind (walking, flying, climbing).
        reach_feet: how far its melee attack reaches, which sets the cubes it threatens.
        enters_occupied_cubes: whether it can move into a cube someone else occupies, and keep
            everyone without it out of its own.
        fastest: its fastest speed, in feet, worked out once from speeds, since every step asks.
    """

    body: base.lib.room.Body
    speeds: dict[str, int]
    reach_feet: int
    enters_occupied_cubes: bool
    fastest: int = dataclasses.field(init=False)

    def __post_init__(self) -> None:
        # Frozen, so this goes around __setattr__, once, while it's being made.
        object.__setattr__(self, "fastest", max(self.speeds.values(), default=0))


@dataclasses.dataclass(frozen=True)
class UnitStats:
    """What a unit's data file will give it, for the slice of the rules the core has so far.

    Fields:
        name: the unit's name, which names its board.
        hit_point_maximum: its hit points when unhurt.
        armor_class: what an attack against it has to beat.
        saving_throw_bonuses: what it adds to a saving throw, by ability.
        defenses: its resistances, vulnerabilities and immunities.
        room: how it takes up room and moves through it.
        melee_attack: what it attacks with in melee, on its turn and for opportunity attacks.
    """

    name: str
    hit_point_maximum: int
    armor_class: int
    saving_throw_bonuses: dict[str, int]
    defenses: base.lib.damage.Defenses
    room: RoomStats
    melee_attack: base.lib.attacks.ToHitAttack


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
    and dice it answers and rolls with.

    Fields:
        core: only for making its board.
        stats: what its data file gives it.
        controller: what answers its choices.
        dice: what it rolls with.
        side: which side of the fight it's on, such as party or monsters; an enemy is a unit on
            another side.
        board: where its own events are published.
        hit_points: its hit points now.
        movement: its feet left this turn and what it has moved, set when its turn starts.
    """

    core: dataclasses.InitVar[base.lib.events.EventCore]
    stats: UnitStats
    controller: base.lib.controller.Controller
    dice: base.lib.dice.Dice
    side: str
    board: base.lib.events.Board = dataclasses.field(init=False)
    hit_points: HitPoints = dataclasses.field(init=False)
    movement: base.lib.movement.Movement = dataclasses.field(
        default_factory=base.lib.movement.Movement, init=False
    )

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
        2. Roll the d20s the modifiers call for and publish them on this unit's board, where its
           rules (Lucky) can change them; choose one as advantage and disadvantage say, and
           publish the same event again on the target's board with that die, where its rules
           (Lucky) can change it. The die is the lowest value there, since every rule on that
           board is on the target's side.
        3. Settle the outcome from the die: a 1 misses, a die in the critical range is a critical
           hit, and any other die is adjudicated.
        4. Publish the outcome: a hit as a PotentialHit, a miss as a Miss. While a rule hearing
           the PotentialHit asks for a reroll, publish the first die and a new one on this unit's
           board and take the lower, then that die on the target's, as in step 2, and settle and
           publish again.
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
        rolled = base.lib.event_kinds.AttackCheckOrSave(
            self, base.lib.dice.D20RollKind.ATTACK_ROLL, roll, roll.roll_d20s(self.dice)
        )
        self.board.publish(rolled)
        rolled.dice = [roll.chosen(rolled.dice)]
        target.board.publish(rolled)
        potential_hit = self.settle_attack(defense, roll, min(rolled.dice))
        self.publish_attack_outcome(potential_hit)
        while potential_hit.reroll:  # Silvery Barbs
            rolled.dice = [potential_hit.die, self.dice.roll(20)]
            self.board.publish(rolled)
            rolled.dice = [min(rolled.dice)]
            target.board.publish(rolled)
            potential_hit = self.settle_attack(defense, roll, min(rolled.dice))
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
            self, target, to_hit_attack, rules, gathering, base.lib.attacks.CRITICAL_FROM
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
        elif die >= defense.attack.critical_from:
            outcome = base.lib.event_kinds.HitOutcome.CRITICAL_HIT
        elif self.adjudicate(defense, roll, die):
            outcome = base.lib.event_kinds.HitOutcome.HIT
        else:
            outcome = base.lib.event_kinds.HitOutcome.MISS
        return base.lib.event_kinds.PotentialHit(defense.attack, defense, roll, die, outcome)

    def publish_attack_outcome(self, potential_hit: base.lib.event_kinds.PotentialHit) -> None:
        """Publish an attack's outcome on this unit's board, then the target's: a hit as the
        PotentialHit itself, a miss as a Miss."""
        target = potential_hit.modifiers.target
        if potential_hit.is_hit():
            self.board.publish(potential_hit)
            target.board.publish(potential_hit)
        else:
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
        turn into a success. Returns the outcome; its success says whether the throw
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
            adjudication, adjudication.total(), adjudication.total() >= dc
        )
        self.board.publish(saving_throw)
        return saving_throw

    def speed(self) -> int:
        """How far it can move in a turn: its fastest speed, in feet."""
        return self.stats.room.fastest

    def is_flier(self) -> bool:
        """True if it has a flying speed, so nothing need be under it."""
        return self.stats.room.speeds.get("flying", 0) > 0

    def is_climber(self) -> bool:
        """True if it has a climbing speed, so climbing costs it nothing extra."""
        return self.stats.room.speeds.get("climbing", 0) > 0

    def is_enemy_of(self, other: Unit) -> bool:
        """True if other is on another side."""
        return self.side != other.side

    def can_share_with(self, other: Unit, is_stopping: bool) -> bool:
        """True if it can be in a cube other occupies: always with enters_occupied_cubes, and
        passing through an ally's cube otherwise, unless the ally has enters_occupied_cubes.

        Arguments:
            other: who is there already.
            is_stopping: whether it would end its move there, which by the book it can't do in
                another's space.
        """
        passing_ally = (
            not is_stopping
            and not self.is_enemy_of(other)
            and not other.stats.room.enters_occupied_cubes
        )
        return self.stats.room.enters_occupied_cubes or passing_ally

    def has_hit_points(self) -> bool:
        """True if it has hit points left, so it can still move and act."""
        return self.hit_points.current > 0

    def move(
        self, room: base.lib.room.Room, path: list[base.lib.room.Cube], willing: bool
    ) -> None:
        """Move along path, cube by cube, until it ends, a step can't be taken, or this unit
        falls; then publish the Move on the room's board, where the Room works out the cubes
        it threatens again.

        Arguments:
            room: where it moves. Its board carries the move's events.
            path: the corners of its box to step to, in order, such as the Room's path search
                gives.
            willing: whether it chose to move. Forced movement doesn't provoke opportunity
                attacks.
        """
        walked: list[base.lib.room.Cube] = []
        goes_on = True
        for end in path:
            if goes_on:
                before = room.placement_of(self).corner
                goes_on = self.take_step(room, end, willing)
                after = room.placement_of(self).corner
                if after != before:
                    walked.append(after)
        room.board.publish(base.lib.event_kinds.Move(self, tuple(walked), willing))

    def watchers(self, room: base.lib.room.Room) -> list[Unit]:
        """The other units threatening any cube this unit's box takes up, in the order they were
        placed in room: the ones that hear it leave a cube, for their opportunity attacks."""
        occupies = room.placement_of(self).occupies
        ids = {watcher for cube in occupies for watcher in room.contents(cube).threatened_by}
        return [
            other
            for other_id, other in room.units.items()
            if other_id in ids and other is not self
        ]

    def take_step(self, room: base.lib.room.Room, end: base.lib.room.Cube, willing: bool) -> bool:
        """Take one step of a move, in these steps:

        1. Check it can enter the next cube, one of its speeds allows the step, and it has the
           movement left to pay for it.
        2. Publish LeavingCube, while it's still where it was, on its own board and on the boards
           of the units threatening the cubes it's leaving, for their opportunity attacks.
        3. Check it still has hit points (an opportunity attack may have dropped it).
        4. Pay the cost, move, and publish EnteringCube (hidden traps, areas).
        5. Fall if nothing is under it.

        Returns whether the move goes on.

        Arguments:
            room: where it moves.
            end: the corner of its box after the step.
            willing: whether it chose to move.
        """
        placement = room.placement_of(self)
        start = placement.corner
        facing = room.facing_for(self, end)
        step = room.step(self, (start, placement.facing), (end, facing), self.movement.moved)
        goes_on = False
        can_enter = room.can_enter(self, room.box_for(self, end, facing), False)
        if can_enter and step is not None and step[0] <= self.movement.left:
            leaving = base.lib.event_kinds.LeavingCube(self, start, end, willing)
            self.board.publish(leaving)
            for watcher in self.watchers(room):
                watcher.board.publish(leaving)
            if self.has_hit_points():
                self.movement = self.movement.after(step[1], step[0])
                room.move_unit(self, end, facing)
                room.board.publish(base.lib.event_kinds.EnteringCube(self, start, end, willing))
                goes_on = not room.fall_if_unsupported(self)
        return goes_on
