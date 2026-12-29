"""Tests of base/lib/events.py: delivery, order, nesting and listenings added mid-delivery."""

import dataclasses

import pytest

import base.lib.event_log
import base.lib.events
import base.test.building

pytestmark = [pytest.mark.events]


@dataclasses.dataclass(frozen=True)
class Ping(base.lib.events.Event):
    """A test event."""


@dataclasses.dataclass(frozen=True)
class Pong(base.lib.events.Event):
    """Another test event."""


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Hears(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """Records which subscription heard each Ping on one board, by its name, into a shared
    list."""

    board: base.lib.events.Board
    heard: list[str]
    name: str

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:  # pylint: disable=unused-argument
        """Record the hearing, and go on listening."""
        self.heard.append(self.name)
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class HearsOnce(Hears):
    """A Hears that stops listening after its first Ping, as Sneak Attack's hold on a target's
    board would."""

    def ping(self, event: Ping) -> bool:
        """Record the hearing, and stop listening."""
        super().ping(event)
        return False


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Choice(Hears):
    """A Hears that is a choice, like a reaction."""

    is_choice = True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class StopsOther(Hears):
    """A Hears that stops another subscription when it hears a Ping."""

    other: base.lib.events.Subscription[base.lib.events.Subscriber]

    def ping(self, event: Ping) -> bool:
        """Record the hearing, then stop the other, and go on listening."""
        super().ping(event)
        self.other.stop()
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Bounce(base.lib.events.Subscription[base.lib.events.Subscriber], base.lib.events.Publisher):
    """Hears a Ping on one board and publishes one on another, so a chain of them passes a Ping
    along, each one deeper. Records each Ping's depth in depths."""

    board: base.lib.events.Board
    to_board: base.lib.events.Board
    depths: list[int]

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:  # pylint: disable=unused-argument
        """Record how deep this Ping is, bounce one to the other board, and go on listening."""
        self.depths.append(self.board.core.depth)
        self.publish(self.to_board, Ping())
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Echoes(base.lib.events.Subscription[base.lib.events.Subscriber], base.lib.events.Publisher):
    """Publishes a Ping on its own board each time it hears one, and keeps each Ping it hears in
    heard."""

    board: base.lib.events.Board
    heard: list[Ping] = dataclasses.field(default_factory=list, init=False)

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:
        """Keep the Ping, publish another on the same board, and go on listening."""
        self.heard.append(event)
        self.publish(self.board, Ping())
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Breaks(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """Raises an error when it hears a Ping on its board."""

    board: base.lib.events.Board

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:
        """Raise."""
        raise RuntimeError(f"broken by {event}")


def new_board() -> base.lib.events.Board:
    """A board on a core of its own."""
    core = base.lib.events.EventCore(base.lib.events.rules_then_choices)
    return core.new_board("test", "test")


def test_only_listenings_for_the_kind_and_board_hear_an_event() -> None:
    """A Pong, and a Ping on another board, go unheard by a Ping listening."""
    board = new_board()
    other_board = board.core.new_board("test", "other")
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(Hears(owner, board, heard, "this board"))
    owner.add_subscription(Hears(owner, other_board, heard, "other board"))
    base.test.building.Publishes().publish(board, Pong())
    base.test.building.Publishes().publish(board, Ping())
    assert heard == ["this board"]


def test_rules_hear_before_choices_then_each_in_the_order_they_started() -> None:
    """Outside a fight, rules hear an event before choices do."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(Choice(owner, board, heard, "first choice"))
    owner.add_subscription(Hears(owner, board, heard, "first rule"))
    owner.add_subscription(Choice(owner, board, heard, "second choice"))
    owner.add_subscription(Hears(owner, board, heard, "second rule"))
    base.test.building.Publishes().publish(board, Ping())
    assert heard == ["first rule", "second rule", "first choice", "second choice"]


def test_a_subscription_stopped_during_delivery_does_not_hear_the_event() -> None:
    """The first subscription stops the second, which then misses the Ping and leaves its owner."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    stopped = Hears(owner, board, heard, "stopped")
    owner.add_subscription(StopsOther(owner, board, heard, "stopper", stopped))
    owner.add_subscription(stopped)
    base.test.building.Publishes().publish(board, Ping())
    assert heard == ["stopper"]
    assert owner.subscriptions == [owner.subscriptions[0]]


def test_a_chain_of_events_goes_as_far_as_its_boards_with_no_limit() -> None:
    """Each Ping sets off another on the next board, down a chain of five, and nobody is asked."""
    first = new_board()
    boards = [first] + [first.core.new_board("test", str(place)) for place in range(5)]
    owner = base.lib.events.Subscriber()
    depths: list[int] = []
    for board, to_board in zip(boards, boards[1:]):
        owner.add_subscription(Bounce(owner, board, to_board, depths))
    base.test.building.Publishes().publish(first, Ping())
    assert depths == [1, 2, 3, 4, 5]


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsAndEchoes(
    base.lib.events.Subscription[base.lib.events.Subscriber], base.lib.events.Publisher
):
    """When it hears a Ping, starts a new Hears on the same board, then publishes a Ping there,
    once. heard is the list the new Hears records into."""

    board: base.lib.events.Board
    heard: list[str]

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:  # pylint: disable=unused-argument
        """Start the new Hears, publish a Ping on the board, and stop listening."""
        self.owner.add_subscription(Hears(self.owner, self.board, self.heard, "added"))
        self.publish(self.board, Ping())
        return False


def test_a_listening_added_mid_delivery_waits_until_the_delivery_ends() -> None:
    """The Hears added while the first Ping is delivered doesn't hear the Ping published inside
    that delivery, but hears the next one."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(AddsAndEchoes(owner, board, heard))
    base.test.building.Publishes().publish(board, Ping())
    assert not heard
    base.test.building.Publishes().publish(board, Ping())
    assert heard == ["added"]


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class AddsThenStops(AddsAndEchoes):
    """When it hears a Ping, starts a new Hears on the same board and stops it at once."""

    def ping(self, event: Ping) -> bool:  # pylint: disable=unused-argument
        """Start the new Hears, stop it while it's still held, and stop listening."""
        added = Hears(self.owner, self.board, self.heard, "added")
        self.owner.add_subscription(added)
        added.stop()
        return False


def test_a_held_listening_that_stops_never_joins_the_board() -> None:
    """A listening stopped while still held is dropped, not added once the delivery ends."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(AddsThenStops(owner, board, heard))
    base.test.building.Publishes().publish(board, Ping())
    base.test.building.Publishes().publish(board, Ping())
    assert not heard
    assert not board.listenings


def test_a_handler_that_returns_false_hears_only_once() -> None:
    """A one-shot listening comes off its board after its first Ping; the other stays on."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    once = HearsOnce(owner, board, heard, "once")
    owner.add_subscription(once)
    owner.add_subscription(Hears(owner, board, heard, "always"))
    for _ in range(2):
        base.test.building.Publishes().publish(board, Ping())
    assert heard == ["once", "always", "always"]
    assert not once.listening_on


def test_a_handler_does_not_hear_what_it_publishes_on_its_own_board() -> None:
    """A listening is out of its board's deliveries while its handler runs, so a Ping it publishes
    there goes to the others but not back to it."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    echoes = Echoes(owner, board)
    owner.add_subscription(echoes)
    owner.add_subscription(Hears(owner, board, heard, "other"))
    base.test.building.Publishes().publish(board, Ping())
    assert len(echoes.heard) == 1
    assert heard == ["other", "other"]


def test_depth_goes_back_down_when_a_listener_raises() -> None:
    board = new_board()
    owner = base.lib.events.Subscriber()
    owner.add_subscription(Breaks(owner, board))
    with pytest.raises(RuntimeError):
        base.test.building.Publishes().publish(board, Ping())
    assert board.core.depth == 0


def test_boards_get_ids_that_never_repeat_and_can_be_looked_up() -> None:
    """Two boards of one kind and name are counted apart, and each is found by its id."""
    core = base.lib.events.EventCore(base.lib.events.rules_then_choices)
    first = core.new_board("unit", "goblin")
    second = core.new_board("unit", "goblin")
    assert (first.board_id, second.board_id) == ("unit:goblin-1", "unit:goblin-2")
    assert core.board("unit:goblin-2") is second


def test_removing_a_board_stops_its_listenings_and_drops_it() -> None:
    """A subscription listening on a removed board stops hearing it, and keeps its other
    listenings."""
    board = new_board()
    other_board = board.core.new_board("test", "other")
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    gone = Hears(owner, board, heard, "gone")
    kept = Hears(owner, other_board, heard, "kept")
    owner.add_subscription(gone)
    owner.add_subscription(kept)
    board.core.remove_board(board)
    base.test.building.Publishes().publish(other_board, Ping())
    assert heard == ["kept"]
    assert not gone.listening_on
    with pytest.raises(KeyError):
        board.core.board(board.board_id)


def test_the_recorder_hears_every_publication_with_its_board_and_depth() -> None:
    """A Ping that sets off another on the next board is logged twice, one level deeper."""
    log = base.test.building.TestRecorder()
    core = base.lib.events.EventCore(base.lib.events.rules_then_choices, log)
    first = core.new_board("test", "first")
    second = core.new_board("test", "second")
    owner = base.lib.events.Subscriber()
    owner.add_subscription(Bounce(owner, first, second, []))
    base.test.building.Publishes().publish(first, Ping())
    assert [
        (entry.board_id, entry.depth) for entry in log.publications()
    ] == [
        ("test:first-1", 1),
        ("test:second-1", 2),
    ]
    assert log.kind_names(second) == ["Ping"]


def test_the_log_records_listenings_starting_stopping_and_hearing() -> None:
    """The log shows a subscription start, hear a Ping, start another that's held and stop it,
    then stop itself, each with how deep events were."""
    log = base.test.building.TestRecorder()
    board = base.test.building.new_core(log).new_board("test", "board")
    owner = base.lib.events.Subscriber()
    owner.add_subscription(AddsThenStops(owner, board, []))
    base.test.building.Publishes().publish(board, Ping())
    assert [describe(entry) for entry in log.entries] == [
        ("ListeningStart", 0, "AddsThenStops", "not held"),
        ("Publication", 1, "", "Ping"),
        ("ListeningStart", 1, "Hears", "held"),
        ("ListeningStop", 1, "Hears", ""),
        ("Hearing", 1, "AddsThenStops", "stops"),
        ("ListeningStop", 1, "AddsThenStops", ""),
    ]


def describe(entry: base.lib.event_log.LogEntry) -> tuple[str, int, str, str]:
    """The entry's kind, depth, subscription's class and what else it says, for comparing."""
    match entry:
        case base.lib.event_log.Publication():
            description = ("", type(entry.event).__name__)
        case base.lib.event_log.ListeningStart():
            held = "held" if entry.is_held else "not held"
            description = (type(entry.subscription).__name__, held)
        case base.lib.event_log.ListeningStop():
            description = (type(entry.subscription).__name__, "")
        case base.lib.event_log.Hearing():
            goes_on = "goes on" if entry.goes_on else "stops"
            description = (type(entry.subscription).__name__, goes_on)
    return (type(entry).__name__, entry.depth, *description)


def test_a_subscription_takes_no_new_attributes_and_keeps_its_own() -> None:
    """A subscription is frozen and slotted: setting a field it has, or one it hasn't, fails."""
    subscription = Hears(base.lib.events.Subscriber(), new_board(), [], "frozen")
    with pytest.raises(dataclasses.FrozenInstanceError):
        subscription.name = "thawed"  # type: ignore[misc]
    with pytest.raises((AttributeError, TypeError)):
        setattr(subscription, "nickname", "thawed")
