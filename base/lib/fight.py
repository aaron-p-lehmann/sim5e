"""Fights: the rules and the simulator at work. A fight starts each unit's turn on that unit's own
board (base/docs/design/events.md, sections 2 and 3)."""

import dataclasses

import base.lib.attacks
import base.lib.event_kinds
import base.lib.events
import base.lib.unit


@dataclasses.dataclass(slots=True, eq=False)
class Fight:
    """A fight: its board, its attack rules and its units in initiative order. core is shared
    with every board in the fight; a turn's start makes the fight its order chooser. The fight's
    own board is for events about the fight itself, such as a unit joining or a round starting,
    which come later; moves go on the room's."""

    core: base.lib.events.EventCore
    rules: base.lib.attacks.AttackRules
    initiative: list[base.lib.unit.Unit]
    board: base.lib.events.Board = dataclasses.field(init=False)
    turn: base.lib.unit.Unit = dataclasses.field(init=False)

    def __post_init__(self) -> None:
        self.board = self.core.new_board("fight", "fight")
        self.turn = self.initiative[0]

    def start_turn(self, unit: base.lib.unit.Unit) -> None:
        """Start unit's turn: from now on its controller orders things that happen at once."""
        self.turn = unit
        self.core.order_chooser = self.order_this_turn
        unit.board.publish(base.lib.event_kinds.TurnStart(unit))

    def order_this_turn(
        self, event: base.lib.events.Event, listenings: list[base.lib.events.Listening]
    ) -> list[base.lib.events.Listening]:
        """The order chooser during a unit's turn: that unit's controller, which the 5e rules say
        picks the order of things that happen at once. It gets the initiative order starting
        from that unit."""
        place = self.initiative.index(self.turn)
        from_this_turn = self.initiative[place:] + self.initiative[:place]
        return self.turn.controller.order(event, listenings, from_this_turn)
