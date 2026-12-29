"""The event log: everything that happens on the boards of one core, in the order it happens
(base/docs/design/events.md, section 5): each publication, each subscription that starts or stops
listening, and each time one hears an event. The core tells the log; the log listens to
nothing."""

import dataclasses

import base.lib.events


@dataclasses.dataclass(frozen=True)
class Publication:
    """An event published on a board, depth events deep."""

    board_id: str
    depth: int
    event: base.lib.events.Event


@dataclasses.dataclass(frozen=True)
class ListeningStart:
    """A subscription started listening for one kind of event on a board. is_held says whether the
    board was delivering, so the listening waited for that delivery to end."""

    board_id: str
    depth: int
    subscription: base.lib.events.Subscription[base.lib.events.Subscriber]
    kind: type[base.lib.events.Event]
    is_held: bool


@dataclasses.dataclass(frozen=True)
class ListeningStop:
    """A subscription stopped listening for one kind of event on a board."""

    board_id: str
    depth: int
    subscription: base.lib.events.Subscription[base.lib.events.Subscriber]
    kind: type[base.lib.events.Event]


@dataclasses.dataclass(frozen=True)
class Hearing:
    """A subscription heard an event on a board. goes_on is what its handler returned: whether it
    went on listening."""

    board_id: str
    depth: int
    subscription: base.lib.events.Subscription[base.lib.events.Subscriber]
    event: base.lib.events.Event
    goes_on: bool


type LogEntry = Publication | ListeningStart | ListeningStop | Hearing


@dataclasses.dataclass(slots=True, eq=False)
class EventLog(base.lib.events.Recorder):
    """Everything its core tells it of, in order. Give it to an EventCore as its recorder."""

    entries: list[LogEntry] = dataclasses.field(default_factory=list, init=False)

    def record_publication(
        self, board: base.lib.events.Board, event: base.lib.events.Event
    ) -> None:
        """Add the publication to the log."""
        self.entries.append(Publication(board.board_id, board.core.depth, event))

    def record_start(
        self, board: base.lib.events.Board, listening: base.lib.events.Listening, is_held: bool
    ) -> None:
        """Add the start of the listening to the log."""
        self.entries.append(
            ListeningStart(
                board.board_id, board.core.depth, listening.subscription, listening.kind, is_held
            )
        )

    def record_stop(
        self, board: base.lib.events.Board, listening: base.lib.events.Listening
    ) -> None:
        """Add the end of the listening to the log."""
        self.entries.append(
            ListeningStop(board.board_id, board.core.depth, listening.subscription, listening.kind)
        )

    def record_hearing(
        self,
        board: base.lib.events.Board,
        listening: base.lib.events.Listening,
        event: base.lib.events.Event,
        goes_on: bool,
    ) -> None:
        """Add the hearing to the log."""
        self.entries.append(
            Hearing(board.board_id, board.core.depth, listening.subscription, event, goes_on)
        )
