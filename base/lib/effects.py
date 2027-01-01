"""Effects every unit can have: its reaction, with the options it could use it on (the
opportunity attack among them), and concentration, which each concentration spell builds on.
Each effect is a Subscription subclass with a method for each event it listens for
(base/docs/design/events.md, section 2, "Effects"). The other options and the spells themselves
come later, from data files and the rules they name."""

import abc
import dataclasses
import typing

import base.lib.event_kinds
import base.lib.events
import base.lib.unit

# fight.py and room.py import this module (a fight's units have reactions, and the room asks who
# still has one), so importing them here at run time would be a cycle. An opportunity attack only
# names them in type hints and calls their methods, so mypy alone needs the imports.
if typing.TYPE_CHECKING:
    import base.lib.fight
    import base.lib.room


@dataclasses.dataclass(frozen=True, slots=True)
class ReactionOption(typing.Protocol):
    """Something a unit can do with its reaction, such as Shield or Uncanny Dodge. Its Reaction
    asks it, in offer(), what to listen for; each of its methods returns whether it used the
    reaction. A frozen dataclass, so every option is too: what changes when one is used is the
    event and the Reaction's listenings, never the option."""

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
        board: base.lib.events.Board,
        kind: type[Kind],
        use: typing.Callable[[base.lib.unit.Unit, Kind], bool],
    ) -> None:
        """Listen on board for kind, and spend the reaction if use says it used it.

        Arguments:
            board: where what could provoke the option is published: the owner's own board for
                an attack on it (Shield), the room's for a unit moving (an opportunity attack).
            kind: what could provoke the option, such as an attack's adjudication for Shield.
            use: the option's method for it. It gets the owner and the event, acts if it chooses
                to, and returns whether it used the reaction.
        """
        self.listen(board, kind, lambda event: self.spend_if(use(self.owner, event)))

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


def has_reaction(unit: base.lib.unit.Unit) -> bool:
    """True if unit has a reaction it hasn't used since its turn last started."""
    return any(
        isinstance(subscription, Reaction) and subscription.is_ready()
        for subscription in unit.subscriptions
    )


@dataclasses.dataclass(frozen=True, slots=True)
class OpportunityAttack(ReactionOption):
    """The book's opportunity attack, which every unit has: when an enemy who chose to move
    leaves a cube its owner threatens for one it doesn't, its owner attacks it once with its melee
    attack, while the enemy is still in reach, spending its reaction. In code until abilities come
    from data files.

    Fields:
        fight: where the attack happens, whose rules settle it.
        room: where the units move, whose board carries each step and whose map says which cubes
            the owner threatens.
    """

    fight: base.lib.fight.Fight
    room: base.lib.room.Room

    def offer(self, reaction: Reaction) -> None:
        reaction.offer(self.room.board, base.lib.event_kinds.LeavingCube, self.leaving_cube)

    def leaving_cube(
        self, owner: base.lib.unit.Unit, event: base.lib.event_kinds.LeavingCube
    ) -> bool:
        """Attack the mover if this step draws an opportunity attack from owner. Returns whether
        it did, which spends the reaction."""
        provoked = (
            event.willing
            and owner.is_enemy_of(event.mover)
            and owner.has_hit_points()
            and self.room.is_leaving_reach(event.mover, owner, event.end)
        )
        if provoked:
            owner.attack(self.fight, event.mover, owner.stats.melee_attack)
        return provoked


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
        self.listen(self.owner.board, base.lib.event_kinds.Damage, self.saving_throw)
        self.listen(
            self.owner.board, base.lib.event_kinds.ConcentrationStart, self.concentration_start
        )
        self.start_spell()

    @abc.abstractmethod
    def start_spell(self) -> None:
        """Start the spell's own listenings, with listen()."""

    def saving_throw(self, event: base.lib.event_kinds.Damage) -> bool:
        """Make the concentration saving throw, and end the spell if it fails. Goes on listening
        while the spell lasts."""
        goes_on = True
        if event.total() > 0:
            saving_throw = self.owner.saving_throw("constitution", max(10, event.total() // 2))
            if not saving_throw.success:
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


# Real rules the tests stand in for, and what each needs before it can be built here. They come
# with the data files that give them to units (Joseph, PR 8, Dec 30).
#
# Close to the book now:
# 1. Adamantine armor: almost exact already. It turns any critical hit against the wearer into a
#    plain hit (test_attacks.py's MakesCriticalHitsAgainstItPlain).
# 2. Improved Critical: ToHitAttack needs a weapon flag, because the rule covers weapon attacks,
#    not melee ones. A setting for 18 would make it Superior Critical too
#    (test_attacks.py's WidensOwnCriticalRange).
# 3. Dodge: it needs to end at the start of the dodger's next turn, and to give advantage on
#    Dexterity saves as well (test_attacks.py's GivesDisadvantageWhenAttacked).
# 4. Legendary Resistance: it needs a count of uses that resets at the Clock's Dawn, and a choice
#    step so it isn't spent on every failed save (test_attacks.py's SucceedsInstead).
#
# Waiting on something not built:
# - Uncanny Dodge, Sneak Attack, cover: they depend on what a unit can see or where it stands,
#   which waits on Rooms.
# - Shield, Silvery Barbs, Bless: they need spell slots, and Silvery Barbs also needs range.
# - Bardic Inspiration: it needs a die that one unit gives another to spend later.
# - Lucky: Joseph is writing that one himself.
# - Flame tongue and a magic +1: these are data-file values, not rules that listen for events.
