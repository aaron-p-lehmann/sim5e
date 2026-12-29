"""Builders the tests share: a core, and an event log tests can read."""

import dataclasses

import base.lib.event_log
import base.lib.events


def describe_entry(entry: base.lib.event_log.LogEntry) -> tuple[str, str, int, str, str]:
    """An event log entry as plain values a test can compare: its kind, board, depth, the class
    of the subscription it's about (empty for a publication), and what else it says: the kind of
    event, and whether a start was held or a hearing goes on."""
    match entry:
        case base.lib.event_log.Publication():
            about = ("", type(entry.event).__name__)
        case base.lib.event_log.ListeningStart():
            held = "held" if entry.is_held else "not held"
            about = (type(entry.subscription).__name__, f"{entry.kind.__name__}, {held}")
        case base.lib.event_log.ListeningStop():
            about = (type(entry.subscription).__name__, entry.kind.__name__)
        case base.lib.event_log.Hearing():
            goes_on = "goes on" if entry.goes_on else "stops"
            about = (type(entry.subscription).__name__, f"{type(entry.event).__name__}, {goes_on}")
    return (type(entry).__name__, entry.board_id, entry.depth, *about)


def new_core(
    recorder: base.lib.events.Recorder | None = None,
) -> base.lib.events.EventCore:
    """A core that orders listenings the way it does outside a fight, telling recorder, if
    given, of everything that happens on its boards."""
    if recorder is None:
        recorder = base.lib.events.NoRecorder()
    return base.lib.events.EventCore(base.lib.events.rules_then_choices, recorder)


@dataclasses.dataclass(slots=True, eq=False)
class TestRecorder(base.lib.event_log.EventLog):
    """An event log with ways for tests to read it, so the production log needs none."""

    __test__ = False  # pytest would otherwise try to collect it as a test class

    def publications(self) -> list[base.lib.event_log.Publication]:
        """The publications, in order, leaving out listenings starting, stopping and hearing."""
        return [
            entry for entry in self.entries if isinstance(entry, base.lib.event_log.Publication)
        ]

    def kind_names(self, board: base.lib.events.Board | None = None) -> list[str]:
        """The name of each published event's kind, in order: on one board, or on all of them, so
        a test can compare the log with a list of names."""
        return [
            type(entry.event).__name__
            for entry in self.publications()
            if board is None or entry.board_id == board.board_id
        ]
