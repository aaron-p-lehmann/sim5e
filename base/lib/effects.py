"""The effects the prototype tries out: Shield, Uncanny Dodge, and concentration with Bless as
its one spell. Each is a Subscription subclass with a method for each event it listens for
(base/docs/design/events.md, section 2, "Effects"). In sim5e proper they'd be data-file rules;
here they're code, to try out the core."""

import abc
import dataclasses
import typing

import base.lib.damage
import base.lib.event_kinds
import base.lib.events
import base.lib.fight
import base.lib.unit

SHIELD_ARMOR_CLASS_BONUS = 5
# The size of the die a blessed creature adds to its attack rolls and saving throws
BLESS_DIE = 4


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ShieldReaction(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A caster who knows Shield: when an attack would hit it, its controller may spend its
    reaction to raise its armor class until the start of its next turn, this attack included.

    Fields:
        owner: the caster, who knows Shield. Its board carries the attacks against it, and its
            turn starts.
        use_when_hit: the caster's data file setting for Shield: whether to cast it when it would
            turn a hit into a miss.
    """

    is_choice = True

    use_when_hit: bool

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.Attack, self.attack)

    def should_cast(self, event: base.lib.event_kinds.Attack) -> bool:
        """Whether to cast Shield against this attack: only when the setting says to and the
        armor class bonus turns the hit into a miss."""
        return self.use_when_hit and not event.hits_against(
            event.armor_class + SHIELD_ARMOR_CLASS_BONUS
        )

    def attack(self, event: base.lib.event_kinds.Attack) -> bool:
        """Cast Shield if the caster is hit, has its reaction, and its setting says to. Goes on
        listening."""
        if (
            event.hits
            and self.owner.reaction_available
            and self.should_cast(event)
        ):
            self.owner.reaction_available = False
            self.owner.add_subscription(ShieldArmor(self.owner))
            event.roll.modifiers.attacker.replace_attack(event, SHIELD_ARMOR_CLASS_BONUS, "Shield")
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ShieldArmor(base.lib.events.Subscription[base.lib.unit.Unit]):
    """Shield's armor class bonus, on attacks against the caster (the owner) until its next turn
    starts."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
        self.listen(self.owner.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Add the bonus to the caster's armor class for this attack, and go on listening."""
        event.armor_class_bonuses.append(SHIELD_ARMOR_CLASS_BONUS)
        return True

    def turn_start(  # pylint: disable=unused-argument
        self, event: base.lib.event_kinds.TurnStart
    ) -> bool:
        """End: the caster's turn has started."""
        self.stop()
        return False


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class UncannyDodge(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A rogue's Uncanny Dodge: when an attack hits it, its controller may spend its reaction to
    halve the attack's damage.

    Fields:
        owner: the rogue, who has Uncanny Dodge. Its board carries the damage it takes.
        use_against_attacks: the rogue's data file setting for Uncanny Dodge: whether to spend
            its reaction on the first attack each round that hits it.
    """

    is_choice = True

    use_against_attacks: bool

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> bool:
        """Halve an attack's damage if the rogue has its reaction and its setting says to. Goes on
        listening."""
        if (
            isinstance(event.cause, base.lib.event_kinds.Attack)
            and self.owner.reaction_available
            and self.use_against_attacks
        ):
            self.owner.reaction_available = False
            event.changes.whole_hit.append(base.lib.damage.Multiply("Uncanny Dodge", 0.5))
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Concentration(base.lib.events.Subscription[base.lib.unit.Unit], base.lib.events.Publisher):
    """A spell its caster (the owner) concentrates on. Taking damage calls for a Constitution
    saving throw (dc 10, or half the damage if that's more), and failing it ends the spell; so
    does the caster starting to concentrate on another spell. Each concentration spell builds on
    this, starting its own listenings in start_spell(); ending the spell stops them all, on every
    board."""

    spell: typing.ClassVar[str]

    def start(self) -> None:
        """Say on the caster's board that it's concentrating on this spell, which ends any other
        it was concentrating on, then listen for what ends this one and start the spell's own
        listenings."""
        self.publish(
            self.owner.board, base.lib.event_kinds.ConcentrationStart(self.owner, self.spell)
        )
        self.listen(self.owner.board, base.lib.event_kinds.Damage, self.damage)
        self.listen(
            self.owner.board, base.lib.event_kinds.ConcentrationStart, self.concentration_start
        )
        self.start_spell()

    @abc.abstractmethod
    def start_spell(self) -> None:
        """Start the spell's own listenings, with listen()."""

    def damage(self, event: base.lib.event_kinds.Damage) -> bool:
        """Make the concentration saving throw, and end the spell if it fails. Goes on listening
        while the spell lasts."""
        goes_on = True
        if event.total() > 0:
            saving_throw = self.owner.saving_throw("constitution", max(10, event.total() // 2))
            if not saving_throw.succeeded:
                self.end("failed concentration check")
                goes_on = False
        return goes_on

    def concentration_start(  # pylint: disable=unused-argument
        self, event: base.lib.event_kinds.ConcentrationStart
    ) -> bool:
        """End: the caster has started concentrating on another spell."""
        self.end("concentrating on another spell")
        return False

    def end(self, reason: str) -> None:
        """End the spell: say so on the caster's board, then stop every listening."""
        self.publish(
            self.owner.board,
            base.lib.event_kinds.ConcentrationEnd(self.owner, self.spell, reason),
        )
        self.stop()


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Bless(Concentration):
    """Bless: while the caster concentrates, up to three creatures add a d4 to their attack rolls
    and saving throws.

    Fields:
        owner: who cast it and concentrates on it. It may be one of the targets.
        fight: where the targets are. A target's attack is published on the board of whoever it
            attacks, so Bless listens on every unit's board in the fight for the targets' attacks,
            and on the fight's board for units that join later.
        targets: the creatures blessed, up to three, as the caster chose.
    """

    spell = "Bless"

    fight: base.lib.fight.Fight
    targets: list[base.lib.unit.Unit]

    def start_spell(self) -> None:
        for unit in self.fight.initiative:
            self.listen(unit.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
        self.listen(self.fight.board, base.lib.event_kinds.UnitJoin, self.unit_join)
        for target in self.targets:
            self.listen(
                target.board, base.lib.event_kinds.SavingThrowModifiers, self.saving_throw_modifiers
            )

    def unit_join(self, event: base.lib.event_kinds.UnitJoin) -> bool:
        """Listen for attacks on the board of the unit that joined, so the targets' attacks on it
        get the d4 too. Goes on listening."""
        self.listen(event.unit.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
        return True

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Add a d4 to a target's attack roll, and go on listening."""
        if event.attacker in self.targets:
            event.roll.bonus_dice.append(BLESS_DIE)
        return True

    def saving_throw_modifiers(self, event: base.lib.event_kinds.SavingThrowModifiers) -> bool:
        """Add a d4 to the target's saving throw, and go on listening."""
        event.roll.bonus_dice.append(BLESS_DIE)
        return True
