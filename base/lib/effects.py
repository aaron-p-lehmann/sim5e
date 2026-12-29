"""The effects the prototype tries out: Shield, Uncanny Dodge, and concentration with Bless as
its one spell. Each is a Subscription subclass with a method for each event it listens for
(base/docs/design/events.md, section 2, "Effects"). In sim5e proper they'd be data-file rules;
here they're code, to try out the core."""

import abc
import typing

import base.lib.damage
import base.lib.event_kinds
import base.lib.events
import base.lib.fight
import base.lib.unit

SHIELD_ARMOR_CLASS_BONUS = 5
# The size of the die a blessed creature adds to its attack rolls and saving throws
BLESS_DIE = 4


class ShieldReaction(base.lib.events.Subscription):
    """A caster who knows Shield: when an attack would hit it, its controller may spend its
    reaction to raise its armor class until the start of its next turn, this attack included."""

    is_choice = True

    def __init__(self, caster: base.lib.unit.Unit, use_when_hit: bool) -> None:
        """Arguments:
        caster: who knows Shield. Its board carries the attacks against it, and its turn starts.
        use_when_hit: the caster's data file setting for Shield: whether to cast it when it would
            turn a hit into a miss.
        """
        super().__init__(caster)
        self.caster = caster
        self.use_when_hit = use_when_hit

    def start(self) -> None:
        self.listen(self.caster.board, base.lib.event_kinds.Attack, self.attack)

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
            and self.caster.reaction_available
            and self.should_cast(event)
        ):
            self.caster.reaction_available = False
            self.caster.add_subscription(ShieldArmor(self.caster))
            event.roll.modifiers.attacker.replace_attack(event, SHIELD_ARMOR_CLASS_BONUS, "Shield")
        return True


class ShieldArmor(base.lib.events.Subscription):
    """Shield's armor class bonus, on attacks against the caster until its next turn starts."""

    def __init__(self, caster: base.lib.unit.Unit) -> None:
        super().__init__(caster)
        self.caster = caster

    def start(self) -> None:
        self.listen(self.caster.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
        self.listen(self.caster.board, base.lib.event_kinds.TurnStart, self.turn_start)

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


class UncannyDodge(base.lib.events.Subscription):
    """A rogue's Uncanny Dodge: when an attack hits it, its controller may spend its reaction to
    halve the attack's damage."""

    is_choice = True

    def __init__(self, rogue: base.lib.unit.Unit, use_against_attacks: bool) -> None:
        """Arguments:
        rogue: who has Uncanny Dodge. Its board carries the damage it takes.
        use_against_attacks: the rogue's data file setting for Uncanny Dodge: whether to spend
            its reaction on the first attack each round that hits it.
        """
        super().__init__(rogue)
        self.rogue = rogue
        self.use_against_attacks = use_against_attacks

    def start(self) -> None:
        self.listen(self.rogue.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> bool:
        """Halve an attack's damage if the rogue has its reaction and its setting says to. Goes on
        listening."""
        if (
            isinstance(event.cause, base.lib.event_kinds.Attack)
            and self.rogue.reaction_available
            and self.use_against_attacks
        ):
            self.rogue.reaction_available = False
            event.changes.whole_hit.append(base.lib.damage.Multiply("Uncanny Dodge", 0.5))
        return True


class Concentration(base.lib.events.Subscription, base.lib.events.Publisher):
    """A spell its caster concentrates on. Taking damage calls for a Constitution saving throw
    (dc 10, or half the damage if that's more), and failing it ends the spell; so does the caster
    starting to concentrate on another spell. Each concentration spell builds on this, starting
    its own listenings in start_spell(); ending the spell stops them all, on every board."""

    spell: typing.ClassVar[str]

    def __init__(self, caster: base.lib.unit.Unit) -> None:
        super().__init__(caster)
        self.caster = caster

    def start(self) -> None:
        """Say on the caster's board that it's concentrating on this spell, which ends any other
        it was concentrating on, then listen for what ends this one and start the spell's own
        listenings."""
        self.publish(
            self.caster.board, base.lib.event_kinds.ConcentrationStart(self.caster, self.spell)
        )
        self.listen(self.caster.board, base.lib.event_kinds.Damage, self.damage)
        self.listen(
            self.caster.board, base.lib.event_kinds.ConcentrationStart, self.concentration_start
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
            saving_throw = self.caster.saving_throw("constitution", max(10, event.total() // 2))
            if saving_throw is not None and not saving_throw.succeeded:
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
            self.caster.board,
            base.lib.event_kinds.ConcentrationEnd(self.caster, self.spell, reason),
        )
        self.stop()


class Bless(Concentration):
    """Bless: while the caster concentrates, up to three creatures add a d4 to their attack rolls
    and saving throws."""

    spell = "Bless"

    def __init__(
        self,
        caster: base.lib.unit.Unit,
        fight: base.lib.fight.Fight,
        targets: list[base.lib.unit.Unit],
    ) -> None:
        """Arguments:
        caster: who cast it and concentrates on it. It may be one of the targets.
        fight: where the targets are. A target's attack is published on the board of whoever it
            attacks, so Bless listens on every unit's board in the fight for the targets' attacks.
        targets: the creatures blessed, up to three, as the caster chose.
        """
        super().__init__(caster)
        self.fight = fight
        self.targets = targets

    def start_spell(self) -> None:
        for unit in self.fight.initiative:
            self.listen(unit.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
        for target in self.targets:
            self.listen(
                target.board, base.lib.event_kinds.SavingThrowModifiers, self.saving_throw_modifiers
            )

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Add a d4 to a target's attack roll, and go on listening."""
        if event.attacker in self.targets:
            event.roll.bonus_dice.append(BLESS_DIE)
        return True

    def saving_throw_modifiers(self, event: base.lib.event_kinds.SavingThrowModifiers) -> bool:
        """Add a d4 to the target's saving throw, and go on listening."""
        event.roll.bonus_dice.append(BLESS_DIE)
        return True
