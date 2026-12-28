"""The event log: every publication on every board of one core, in the order they happen
(base/docs/design/events.md, section 5). The core tells the log; the log listens to nothing."""

import dataclasses

import base.lib.events


@dataclasses.dataclass(frozen=True)
class LogEntry:
    """One publication: the board it was on, how many events deep it was, and the event."""

    board_id: str
    depth: int
    event: base.lib.events.Event


@dataclasses.dataclass(slots=True, eq=False)
class EventLog(base.lib.events.PublicationRecorder):
    """Every publication its core tells it of, in order. Give it to an EventCore as its
    recorder."""

    entries: list[LogEntry] = dataclasses.field(default_factory=list, init=False)

    def record(
        self, board: base.lib.events.Board, event: base.lib.events.Event, depth: int
    ) -> None:
        """Add the publication to the log."""
        self.entries.append(LogEntry(board.board_id, depth, event))

    def kind_names(self, board: base.lib.events.Board | None = None) -> list[str]:
        """The name of each recorded event's kind, in order: on one board, or on all of them."""
        return [
            type(entry.event).__name__
            for entry in self.entries
            if board is None or entry.board_id == board.board_id
        ]
