"""Tests of base/lib/events.py: delivery, order, nesting and listenings added mid-delivery."""

import dataclasses

import pytest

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
class HearsReaction(Hears):
    """A Hears that is a choice, like a reaction."""

    is_choice = True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class HearsAndStopsAnother(Hears):
    """A Hears that stops another subscription when it hears a Ping."""

    other: base.lib.events.Subscription[base.lib.events.Subscriber]

    def ping(self, event: Ping) -> bool:
        """Record the hearing, then stop the other, and go on listening."""
        super().ping(event)
        self.other.stop()
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class PassesAlongToNextBoard(base.lib.events.Subscription[base.lib.events.Subscriber]):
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
        self.to_board.publish(Ping())
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class PublishesOnOwnBoard(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """Publishes a Ping on its own board each time it hears one, and keeps each Ping it hears in
    heard."""

    board: base.lib.events.Board
    heard: list[Ping] = dataclasses.field(default_factory=list, init=False)

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:
        """Keep the Ping, publish another on the same board, and go on listening."""
        self.heard.append(event)
        self.board.publish(Ping())
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class RaisesWhenHearing(base.lib.events.Subscription[base.lib.events.Subscriber]):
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
    board.publish(Pong())
    board.publish(Ping())
    assert heard == ["this board"]


def test_rules_hear_before_choices() -> None:
    """Outside a fight, rules hear an event before choices do. Which rule or which choice hears
    first isn't promised, so the test doesn't check it."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(HearsReaction(owner, board, heard, "first choice"))
    owner.add_subscription(Hears(owner, board, heard, "first rule"))
    owner.add_subscription(HearsReaction(owner, board, heard, "second choice"))
    owner.add_subscription(Hears(owner, board, heard, "second rule"))
    board.publish(Ping())
    assert set(heard[:2]) == {"first rule", "second rule"}
    assert set(heard[2:]) == {"first choice", "second choice"}


def test_a_subscription_stopped_during_delivery_does_not_hear_the_event() -> None:
    """The first subscription stops the second, which then misses the Ping and leaves its owner."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    stopped = Hears(owner, board, heard, "stopped")
    owner.add_subscription(HearsAndStopsAnother(owner, board, heard, "stopper", stopped))
    owner.add_subscription(stopped)
    board.publish(Ping())
    assert heard == ["stopper"]
    assert owner.subscriptions == [owner.subscriptions[0]]


def test_a_chain_of_events_goes_as_far_as_its_boards_with_no_limit() -> None:
    """Each Ping sets off another on the next board, down a chain of five, and nobody is asked."""
    first = new_board()
    boards = [first] + [first.core.new_board("test", str(place)) for place in range(5)]
    owner = base.lib.events.Subscriber()
    depths: list[int] = []
    for board, to_board in zip(boards, boards[1:]):
        owner.add_subscription(PassesAlongToNextBoard(owner, board, to_board, depths))
    first.publish(Ping())
    assert depths == [1, 2, 3, 4, 5]


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class StartsListenerMidDelivery(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """When it hears a Ping, starts a new Hears on the same board, then publishes a Ping there,
    once. heard is the list the new Hears records into."""

    board: base.lib.events.Board
    heard: list[str]

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:  # pylint: disable=unused-argument
        """Start the new Hears, publish a Ping on the board, and stop listening."""
        self.owner.add_subscription(Hears(self.owner, self.board, self.heard, "added"))
        self.board.publish(Ping())
        return False


def test_a_listening_added_mid_delivery_waits_until_the_delivery_ends() -> None:
    """The Hears added while the first Ping is delivered doesn't hear the Ping published inside
    that delivery, but hears the next one."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(StartsListenerMidDelivery(owner, board, heard))
    board.publish(Ping())
    assert not heard
    board.publish(Ping())
    assert heard == ["added"]


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class StopsHeldListener(StartsListenerMidDelivery):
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
    owner.add_subscription(StopsHeldListener(owner, board, heard))
    board.publish(Ping())
    board.publish(Ping())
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
        board.publish(Ping())
    assert heard == ["once", "always", "always"]
    assert not once.listening_on


def test_a_handler_does_not_hear_what_it_publishes_on_its_own_board() -> None:
    """A listening is out of its board's deliveries while its handler runs, so a Ping it publishes
    there goes to the others but not back to it."""
    board = new_board()
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    publishes = PublishesOnOwnBoard(owner, board)
    owner.add_subscription(publishes)
    owner.add_subscription(Hears(owner, board, heard, "other"))
    board.publish(Ping())
    assert len(publishes.heard) == 1
    assert heard == ["other", "other"]


def test_a_handler_does_not_hear_its_event_bounced_back_from_another_board() -> None:
    """A listener on board one passes a Ping to board two, whose listener passes one back. The
    first listener is still handling, so it doesn't hear the bounce and the chain ends there;
    another listener on board one hears both Pings."""
    board_one = new_board()
    board_two = board_one.core.new_board("test", "two")
    owner = base.lib.events.Subscriber()
    depths: list[int] = []
    heard: list[str] = []
    owner.add_subscription(PassesAlongToNextBoard(owner, board_one, board_two, depths))
    owner.add_subscription(PassesAlongToNextBoard(owner, board_two, board_one, depths))
    owner.add_subscription(Hears(owner, board_one, heard, "other"))
    board_one.publish(Ping())
    assert depths == [1, 2]
    assert heard == ["other", "other"]


def test_depth_goes_back_down_when_a_listener_raises() -> None:
    board = new_board()
    owner = base.lib.events.Subscriber()
    owner.add_subscription(RaisesWhenHearing(owner, board))
    with pytest.raises(RuntimeError):
        board.publish(Ping())
    assert board.core.depth == 0


def test_boards_get_ids_that_never_repeat_and_can_be_looked_up() -> None:
    """Two boards of one kind and name are counted apart, and each is found by its id."""
    core = base.lib.events.EventCore(base.lib.events.rules_then_choices)
    first = core.new_board("unit", "goblin")
    second = core.new_board("unit", "goblin")
    assert (first.board_id, second.board_id) == ("unit:goblin-1", "unit:goblin-2")
    assert core.board("unit:goblin-2") is second


def test_removing_a_board_stops_its_listenings_and_drops_it() -> None:
    """Both subscriptions hear their boards until one board is removed; then the one listening on
    it stops hearing it, and the other keeps its listening."""
    board = new_board()
    other_board = board.core.new_board("test", "other")
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    gone = Hears(owner, board, heard, "gone")
    kept = Hears(owner, other_board, heard, "kept")
    owner.add_subscription(gone)
    owner.add_subscription(kept)
    board.publish(Ping())
    other_board.publish(Ping())
    assert heard == ["gone", "kept"]
    assert board.core.board(board.board_id) is board
    heard.clear()
    board.core.remove_board(board)
    other_board.publish(Ping())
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
    owner.add_subscription(PassesAlongToNextBoard(owner, first, second, []))
    first.publish(Ping())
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
    owner.add_subscription(StopsHeldListener(owner, board, []))
    board.publish(Ping())
    assert [base.test.building.describe_entry(entry) for entry in log.entries] == [
        ("ListeningStart", "test:board-1", 0, "StopsHeldListener", "Ping, not held"),
        ("Publication", "test:board-1", 1, "", "Ping"),
        ("ListeningStart", "test:board-1", 1, "Hears", "Ping, held"),
        ("ListeningStop", "test:board-1", 1, "Hears", "Ping"),
        ("Hearing", "test:board-1", 1, "StopsHeldListener", "Ping, stops"),
        ("ListeningStop", "test:board-1", 1, "StopsHeldListener", "Ping"),
    ]
