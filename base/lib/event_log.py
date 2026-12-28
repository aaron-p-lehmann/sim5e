"""The event log: one subscriber that records the events on the boards it watches, in the order
they're heard (base/docs/design/events.md, section 5)."""

import dataclasses

import base.lib.events


@dataclasses.dataclass(slots=True, eq=False)
class EventLog(base.lib.events.Subscriber):
    """Every event heard on the boards it watches, in order."""

    events: list[base.lib.events.Event] = dataclasses.field(default_factory=list, init=False)

    def watch(
        self, board: base.lib.events.Board, kinds: list[type[base.lib.events.Event]]
    ) -> None:
        """Record events of these kinds on this board, from now on."""
        self.add_subscription(LogSubscription(self, board, kinds))

    def kind_names(self) -> list[str]:
        """The name of each recorded event's kind, in order."""
        return [type(event).__name__ for event in self.events]


class LogSubscription(base.lib.events.Subscription):
    """The event log's listening on one board."""

    def __init__(
        self,
        log: EventLog,
        board: base.lib.events.Board,
        kinds: list[type[base.lib.events.Event]],
    ) -> None:
        super().__init__(log)
        self.log = log
        self.board = board
        self.kinds = kinds

    def start(self) -> None:
        for kind in self.kinds:
            self.listen(self.board, kind, self.record)

    def record(self, event: base.lib.events.Event) -> bool:
        """Add the event to the log, and go on listening."""
        self.log.events.append(event)
        return True
