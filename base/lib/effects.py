"""The effects the prototype tries out: a unit's reaction with Shield and Uncanny Dodge as its
options, and concentration with Bless as its one spell. Each effect is a Subscription subclass
with a method for each event it listens for (base/docs/design/events.md, section 2, "Effects");
a reaction's options are what its Reaction listens for. In sim5e proper they'd be data-file
rules; here they're code, to try out the core."""

import abc
import dataclasses
import typing

import base.lib.damage
import base.lib.event_kinds
import base.lib.events
import base.lib.unit

SHIELD_ARMOR_CLASS_BONUS = 5
# The size of the die a blessed creature adds to its attack rolls and saving throws
BLESS_DIE = 4


class ReactionOption(typing.Protocol):
    """Something a unit can do with its reaction, such as Shield or Uncanny Dodge. Its Reaction
    asks it, in offer(), what to listen for; each of its methods returns whether it used the
    reaction."""

    __slots__ = ()

    def offer(self, reaction: "Reaction") -> None:
        """Have the reaction listen for what could provoke this option, with reaction.offer()."""


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Reaction(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A unit's one reaction a round, and the options it could use it on. It listens on its
    owner's board for whatever could provoke any option. When an option uses it, it stops those
    listenings, so no other option can spend a second reaction, and it puts them back when its
    owner's turn starts.

    Fields:
        owner: the unit whose reaction it is. Its board carries what provokes the options, and
            its turn starts.
        options: what the unit can do with its reaction, from its data file: Shield, Uncanny
            Dodge and so on. Only one of them is used each round.
    """

    is_choice = True

    options: list[ReactionOption]

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.TurnStart, self.turn_start)
        self.get_ready()

    def get_ready(self) -> None:
        """Listen for what could provoke each option."""
        for option in self.options:
            option.offer(self)

    def is_ready(self) -> bool:
        """True if the reaction hasn't been used since the owner's turn last started."""
        return any(
            listening.kind is not base.lib.event_kinds.TurnStart
            for _, listening in self.listening_on
        )

    def offer[Kind: base.lib.events.Event](
        self,
        kind: type[Kind],
        use: typing.Callable[[base.lib.unit.Unit, Kind], bool],
    ) -> None:
        """Listen on the owner's board for kind, and spend the reaction if use says it used it.

        Arguments:
            kind: what could provoke the option, such as an attack's adjudication for Shield.
            use: the option's method for it. It gets the owner and the event, acts if it chooses
                to, and returns whether it used the reaction.
        """
        self.listen(self.owner.board, kind, lambda event: self.spend_if(use(self.owner, event)))

    def spend_if(self, used: bool) -> bool:
        """Stop every option's listening if the reaction was used. Returns whether the listening
        that heard the event goes on."""
        if used:
            for board, listening in list(self.listening_on):
                if listening.kind is not base.lib.event_kinds.TurnStart:
                    self.stop_hearing(board, listening)
        return not used

    def turn_start(  # pylint: disable=unused-argument
        self, event: base.lib.event_kinds.TurnStart
    ) -> bool:
        """Get the reaction back if it was used, and go on listening."""
        if not self.is_ready():
            self.get_ready()
        return True


@dataclasses.dataclass(frozen=True, slots=True)
class ShieldReaction(ReactionOption):
    """Casting Shield with the reaction: when an attack would hit the caster, raise its armor
    class until the start of its next turn, this attack included.

    Fields:
        use_when_hit: the caster's data file setting for Shield: whether to cast it when it would
            turn a hit into a miss.
    """

    use_when_hit: bool

    def offer(self, reaction: "Reaction") -> None:
        reaction.offer(base.lib.event_kinds.AttackAdjudication, self.attack_adjudication)

    def should_cast(self, event: base.lib.event_kinds.AttackAdjudication) -> bool:
        """Whether to cast Shield against this attack: only when the setting says to and the
        armor class bonus turns the hit into a miss."""
        armor_class = event.total_armor_class() + SHIELD_ARMOR_CLASS_BONUS
        return self.use_when_hit and not event.modifiers.rules.hits(
            event.die, event.total(), armor_class
        )

    def attack_adjudication(
        self, caster: base.lib.unit.Unit, event: base.lib.event_kinds.AttackAdjudication
    ) -> bool:
        """Cast Shield if the attack is against the caster and hits as things stand, and its
        setting says to. Returns whether it was cast."""
        cast = event.modifiers.target is caster and event.is_hit() and self.should_cast(event)
        if cast:
            caster.add_subscription(ShieldArmor(caster))
            event.armor_class_bonuses.append(SHIELD_ARMOR_CLASS_BONUS)
        return cast


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ShieldArmor(base.lib.events.Subscription[base.lib.unit.Unit]):
    """Shield's armor class bonus, on attacks against the caster (the owner) until its next turn
    starts."""

    def start(self) -> None:
        self.listen(
            self.owner.board, base.lib.event_kinds.AttackAdjudication, self.attack_adjudication
        )
        self.listen(self.owner.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def attack_adjudication(self, event: base.lib.event_kinds.AttackAdjudication) -> bool:
        """Add the bonus to the caster's armor class if the attack is against the caster, and go
        on listening."""
        if event.modifiers.target is self.owner:
            event.armor_class_bonuses.append(SHIELD_ARMOR_CLASS_BONUS)
        return True

    def turn_start(  # pylint: disable=unused-argument
        self, event: base.lib.event_kinds.TurnStart
    ) -> bool:
        """End: the caster's turn has started."""
        self.stop()
        return False


@dataclasses.dataclass(frozen=True, slots=True)
class UncannyDodge(ReactionOption):
    """A rogue's Uncanny Dodge with the reaction: when an attack hits it, halve the attack's
    damage.

    Fields:
        use_against_attacks: the rogue's data file setting for Uncanny Dodge: whether to use it on
            the first attack that hits it while it has its reaction.
    """

    use_against_attacks: bool

    def offer(self, reaction: "Reaction") -> None:
        reaction.offer(base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(
        self, rogue: base.lib.unit.Unit, event: base.lib.event_kinds.DamageModifiers
    ) -> bool:
        """Halve an attack's damage to the rogue if its setting says to. Returns whether it was
        used."""
        used = (
            isinstance(event.cause, base.lib.event_kinds.Attack)
            and event.target is rogue
            and self.use_against_attacks
        )
        if used:
            event.changes.whole_hit.append(base.lib.damage.Multiply("Uncanny Dodge", 0.5))
        return used


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Concentration(base.lib.events.Subscription[base.lib.unit.Unit]):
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
        self.owner.board.publish(base.lib.event_kinds.ConcentrationStart(self.owner, self.spell))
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
            if not saving_throw.is_success():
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
        ended = base.lib.event_kinds.ConcentrationEnd(self.owner, self.spell, reason)
        self.owner.board.publish(ended)
        self.stop()


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Bless(Concentration):
    """Bless: while the caster concentrates, up to three creatures add a d4 to their attack rolls
    and saving throws.

    Fields:
        owner: who cast it and concentrates on it. It may be one of the targets.
        targets: the creatures blessed, up to three, as the caster chose. An attack's modifiers
            and a saving throw's are gathered on the board of whoever makes it, so Bless listens on
            each target's board.
    """

    spell = "Bless"

    targets: list[base.lib.unit.Unit]

    def start_spell(self) -> None:
        for target in self.targets:
            self.listen(target.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
            self.listen(
                target.board, base.lib.event_kinds.SavingThrowModifiers, self.saving_throw_modifiers
            )

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Add a d4 to a target's attack roll, and go on listening."""
        event.roll.bonus_dice.append(BLESS_DIE)
        return True

    def saving_throw_modifiers(self, event: base.lib.event_kinds.SavingThrowModifiers) -> bool:
        """Add a d4 to the target's saving throw, and go on listening."""
        event.roll.bonus_dice.append(BLESS_DIE)
        return True
