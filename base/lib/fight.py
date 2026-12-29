"""Fights: the rules and the simulator at work. A fight publishes turn order on its own board
(base/docs/design/events.md, sections 2 and 3)."""

import dataclasses

import base.lib.attacks
import base.lib.event_kinds
import base.lib.events
import base.lib.unit


@dataclasses.dataclass(slots=True, eq=False)
class Fight(base.lib.events.Publisher):
    """A fight: its board, its attack rules and its units in initiative order. core is shared
    with every board in the fight; a turn's start makes the fight its order chooser."""

    core: base.lib.events.EventCore
    rules: base.lib.attacks.AttackRules
    initiative: list[base.lib.unit.Unit]
    board: base.lib.events.Board = dataclasses.field(init=False)
    turn: base.lib.unit.Unit = dataclasses.field(init=False)

    def __post_init__(self) -> None:
        self.board = self.core.new_board("fight", "fight")
        self.turn = self.initiative[0]
        for unit in self.initiative:
            unit.add_subscription(ReactionRecovery(unit))

    def add_unit(self, unit: base.lib.unit.Unit, place: int) -> None:
        """Add unit to the fight after it has started, and say so on the fight's board.

        Arguments:
            unit: the unit joining, such as a summoned creature or reinforcements.
            place: where it goes in the initiative order, counted from 0, as the caller decides
                (a summoned creature often acts right after its summoner).
        """
        self.initiative.insert(place, unit)
        unit.add_subscription(ReactionRecovery(unit))
        self.publish(self.board, base.lib.event_kinds.UnitJoin(unit))

    def start_turn(self, unit: base.lib.unit.Unit) -> None:
        """Start unit's turn: from now on its controller orders things that happen at once."""
        self.turn = unit
        self.core.order_chooser = self.order_this_turn
        self.publish(unit.board, base.lib.event_kinds.TurnStart(unit))

    def order_this_turn(
        self, event: base.lib.events.Event, listenings: list[base.lib.events.Listening]
    ) -> list[base.lib.events.Listening]:
        """The order chooser during a unit's turn: that unit's controller, which the 5e rules say
        picks the order of things that happen at once. It gets the initiative order starting
        from that unit."""
        place = self.initiative.index(self.turn)
        from_this_turn = self.initiative[place:] + self.initiative[:place]
        return self.turn.controller.order(event, listenings, from_this_turn)


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ReactionRecovery(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A unit (the owner) gets its reaction back when its turn starts."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def turn_start(  # pylint: disable=unused-argument
        self, event: base.lib.event_kinds.TurnStart
    ) -> bool:
        """Give the unit its reaction back, and go on listening."""
        self.owner.reaction_available = True
        return True
