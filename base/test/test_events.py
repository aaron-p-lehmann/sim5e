"""Tests of base/lib/events.py: delivery, order and nesting."""

import dataclasses

import pytest

import base.lib.event_log
import base.lib.events

pytestmark = [pytest.mark.events]


class Answer(base.lib.events.NestingDecider):  # pylint: disable=too-few-public-methods
    """A nesting decider that gives the answers it was given, in order, and counts how often it's
    asked."""

    def __init__(self, answers: list[bool]) -> None:
        self.answers = list(answers)
        self.asked = 0

    def should_go_on_past_nesting_limit(  # pylint: disable=unused-argument
        self, event: base.lib.events.Event
    ) -> bool:
        """The next answer."""
        self.asked += 1
        return self.answers.pop(0)


@dataclasses.dataclass(frozen=True)
class Ping(base.lib.events.Event):
    """A test event."""

    answer: Answer

    def decider(self) -> Answer:
        return self.answer


@dataclasses.dataclass(frozen=True)
class Pong(base.lib.events.Event):
    """Another test event."""

    answer: Answer

    def decider(self) -> Answer:
        return self.answer


class Hears(base.lib.events.Subscription):
    """Records which subscription heard each Ping on one board, into a shared list."""

    def __init__(
        self,
        owner: base.lib.events.Subscriber,
        board: base.lib.events.Board,
        heard: list[str],
        name: str,
    ) -> None:
        super().__init__(owner)
        self.board = board
        self.heard = heard
        self.name = name

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:  # pylint: disable=unused-argument
        """Record the hearing, and go on listening."""
        self.heard.append(self.name)
        return True


class HearsOnce(Hears):
    """A Hears that stops listening after its first Ping, as Sneak Attack's hold on a target's
    board would."""

    def ping(self, event: Ping) -> bool:
        """Record the hearing, and stop listening."""
        super().ping(event)
        return False


class Choice(Hears):
    """A Hears that is a choice, like a reaction."""

    is_choice = True


class StopsOther(Hears):
    """A Hears that stops another subscription when it hears a Ping."""

    def __init__(
        self,
        owner: base.lib.events.Subscriber,
        board: base.lib.events.Board,
        heard: list[str],
        other: base.lib.events.Subscription,
    ) -> None:
        super().__init__(owner, board, heard, "stopper")
        self.other = other

    def ping(self, event: Ping) -> bool:
        """Record the hearing, then stop the other, and go on listening."""
        super().ping(event)
        self.other.stop()
        return True


class Bounce(base.lib.events.Subscription, base.lib.events.Publisher):
    """Hears a Ping on one board and publishes one on another, so a chain of them passes a Ping
    along, each one deeper."""

    def __init__(
        self,
        owner: base.lib.events.Subscriber,
        board: base.lib.events.Board,
        to_board: base.lib.events.Board,
        depths: list[int],
    ) -> None:
        super().__init__(owner)
        self.board = board
        self.to_board = to_board
        self.depths = depths

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:
        """Record how deep this Ping is, bounce one to the other board if it may go on, and go on
        listening."""
        self.depths.append(self.board.core.depth)
        bounced = Ping(event.answer)
        if self.may_go_on(self.to_board, bounced):
            self.publish(self.to_board, bounced)
        return True


class Echoes(base.lib.events.Subscription, base.lib.events.Publisher):
    """Publishes a Ping on its own board each time it hears one, and counts what it hears."""

    def __init__(self, owner: base.lib.events.Subscriber, board: base.lib.events.Board) -> None:
        super().__init__(owner)
        self.board = board
        self.heard = 0

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:
        """Count the Ping, publish another on the same board, and go on listening."""
        self.heard += 1
        self.publish(self.board, Ping(event.answer))
        return True


class Breaks(base.lib.events.Subscription):
    """Raises an error when it hears a Ping."""

    def __init__(self, owner: base.lib.events.Subscriber, board: base.lib.events.Board) -> None:
        super().__init__(owner)
        self.board = board

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> bool:
        """Raise."""
        raise RuntimeError(f"broken by {event}")


def new_board(nesting_limit: int) -> base.lib.events.Board:
    """A board on a core of its own."""
    core = base.lib.events.EventCore(nesting_limit, base.lib.events.rules_then_choices)
    return core.new_board("test", "test")


def test_only_listenings_for_the_kind_and_board_hear_an_event() -> None:
    """A Pong, and a Ping on another board, go unheard by a Ping listening."""
    board = new_board(5)
    other_board = board.core.new_board("test", "other")
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(Hears(owner, board, heard, "this board"))
    owner.add_subscription(Hears(owner, other_board, heard, "other board"))
    base.lib.events.Publisher().publish(board, Pong(Answer([])))
    base.lib.events.Publisher().publish(board, Ping(Answer([])))
    assert heard == ["this board"]


def test_rules_hear_before_choices_then_each_in_the_order_they_started() -> None:
    """Outside a fight, rules hear an event before choices do."""
    board = new_board(5)
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    owner.add_subscription(Choice(owner, board, heard, "first choice"))
    owner.add_subscription(Hears(owner, board, heard, "first rule"))
    owner.add_subscription(Choice(owner, board, heard, "second choice"))
    owner.add_subscription(Hears(owner, board, heard, "second rule"))
    base.lib.events.Publisher().publish(board, Ping(Answer([])))
    assert heard == ["first rule", "second rule", "first choice", "second choice"]


def test_a_subscription_stopped_during_delivery_does_not_hear_the_event() -> None:
    """The first subscription stops the second, which then misses the Ping and leaves its owner."""
    board = new_board(5)
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    stopped = Hears(owner, board, heard, "stopped")
    owner.add_subscription(StopsOther(owner, board, heard, stopped))
    owner.add_subscription(stopped)
    base.lib.events.Publisher().publish(board, Ping(Answer([])))
    assert heard == ["stopper"]
    assert owner.subscriptions == [owner.subscriptions[0]]


@pytest.mark.parametrize(
    ("nesting_limit", "answers", "depths"),
    [
        (3, [False], [1, 2, 3]),
        (1, [True, True, False], [1, 2, 3]),
        (2, [True, False], [1, 2, 3]),
    ],
)
def test_past_the_nesting_limit_each_step_asks_until_told_no(
    nesting_limit: int, answers: list[bool], depths: list[int]
) -> None:
    """Each Ping sets off another on the next board, down a chain of five. Under the limit nobody
    is asked; at it, each step is asked."""
    first = new_board(nesting_limit)
    boards = [first] + [first.core.new_board("test", str(place)) for place in range(5)]
    owner = base.lib.events.Subscriber()
    heard_depths: list[int] = []
    for board, to_board in zip(boards, boards[1:]):
        owner.add_subscription(Bounce(owner, board, to_board, heard_depths))
    answer = Answer(answers)
    base.lib.events.Publisher().publish(first, Ping(answer))
    assert heard_depths == depths
    assert answer.asked == len(answers)


def test_a_handler_that_returns_false_hears_only_once() -> None:
    """A one-shot listening comes off its board after its first Ping; the other stays on."""
    board = new_board(5)
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    once = HearsOnce(owner, board, heard, "once")
    owner.add_subscription(once)
    owner.add_subscription(Hears(owner, board, heard, "always"))
    for _ in range(2):
        base.lib.events.Publisher().publish(board, Ping(Answer([])))
    assert heard == ["once", "always", "always"]
    assert not once.listening_on


def test_a_handler_does_not_hear_what_it_publishes_on_its_own_board() -> None:
    """A listening is out of its board's deliveries while its handler runs, so a Ping it publishes
    there goes to the others but not back to it."""
    board = new_board(5)
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    echoes = Echoes(owner, board)
    owner.add_subscription(echoes)
    owner.add_subscription(Hears(owner, board, heard, "other"))
    base.lib.events.Publisher().publish(board, Ping(Answer([])))
    assert echoes.heard == 1
    assert heard == ["other", "other"]


def test_depth_goes_back_down_when_a_listener_raises() -> None:
    board = new_board(5)
    owner = base.lib.events.Subscriber()
    owner.add_subscription(Breaks(owner, board))
    with pytest.raises(RuntimeError):
        base.lib.events.Publisher().publish(board, Ping(Answer([])))
    assert board.core.depth == 0


def test_boards_get_ids_that_never_repeat_and_can_be_looked_up() -> None:
    """Two boards of one kind and name are counted apart, and each is found by its id."""
    core = base.lib.events.EventCore(5, base.lib.events.rules_then_choices)
    first = core.new_board("unit", "goblin")
    second = core.new_board("unit", "goblin")
    assert (first.board_id, second.board_id) == ("unit:goblin-1", "unit:goblin-2")
    assert core.board("unit:goblin-2") is second


def test_removing_a_board_stops_its_listenings_and_drops_it() -> None:
    """A subscription listening on a removed board stops hearing it, and keeps its other
    listenings."""
    board = new_board(5)
    other_board = board.core.new_board("test", "other")
    owner = base.lib.events.Subscriber()
    heard: list[str] = []
    gone = Hears(owner, board, heard, "gone")
    kept = Hears(owner, other_board, heard, "kept")
    owner.add_subscription(gone)
    owner.add_subscription(kept)
    board.core.remove_board(board)
    base.lib.events.Publisher().publish(other_board, Ping(Answer([])))
    assert heard == ["kept"]
    assert not gone.listening_on
    with pytest.raises(KeyError):
        board.core.board(board.board_id)


def test_the_recorder_hears_every_publication_with_its_board_and_depth() -> None:
    """A Ping that sets off another on the next board is logged twice, one level deeper."""
    log = base.lib.event_log.EventLog()
    core = base.lib.events.EventCore(5, base.lib.events.rules_then_choices, log)
    first = core.new_board("test", "first")
    second = core.new_board("test", "second")
    owner = base.lib.events.Subscriber()
    owner.add_subscription(Bounce(owner, first, second, []))
    base.lib.events.Publisher().publish(first, Ping(Answer([])))
    assert [(entry.board_id, entry.depth) for entry in log.entries] == [
        ("test:first-1", 1),
        ("test:second-1", 2),
    ]
    assert log.kind_names(second) == ["Ping"]
