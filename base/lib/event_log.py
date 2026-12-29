"""The event log: everything that happens on the boards of one core, in the order it happens
(base/docs/design/events.md, section 2, "The event log"): each publication, each subscription
that starts or stops listening, and each time one hears an event. The core tells the log; the log
listens to nothing. A publication's entry holds a copy of the event as it was published, and each
hearing's entry a copy as that listener left it, because rules go on gathering into the event's
lists."""

import dataclasses
import typing

import base.lib.events


def copy_values[Value](value: Value) -> Value:
    """A copy of value as it is now, so later changes to the original don't show in it. Lists,
    dictionaries, sets and dataclasses are copied all the way down; a subscriber, such as a unit,
    is the same subscriber, because an event only names it. Anything else is kept as it is, since
    the rest an event carries (numbers, strings, fractions, classes) doesn't change."""
    result: object
    match value:
        case base.lib.events.Subscriber():
            result = value
        case list():
            result = [copy_values(item) for item in value]
        case dict():
            result = {key: copy_values(item) for key, item in value.items()}
        case set():
            result = {copy_values(item) for item in value}
        case _ if dataclasses.is_dataclass(value) and not isinstance(value, type):
            result = dataclasses.replace(
                value,
                **{
                    field.name: copy_values(getattr(value, field.name))
                    for field in dataclasses.fields(value)
                    if field.init
                },
            )
        case _:
            result = value
    return typing.cast(Value, result)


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
        """Add the publication to the log, with a copy of the event as it is now."""
        self.entries.append(Publication(board.board_id, board.core.depth, copy_values(event)))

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
        """Add the hearing to the log, with a copy of the event as the listener's handler left it,
        so the log shows what each listener added."""
        self.entries.append(
            Hearing(
                board.board_id,
                board.core.depth,
                listening.subscription,
                copy_values(event),
                goes_on,
            )
        )
