"""Tests of base/lib/events.py: delivery, order and nesting."""

import dataclasses

import pytest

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

    def ping(self, event: Ping) -> None:  # pylint: disable=unused-argument
        """Record the hearing."""
        self.heard.append(self.name)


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

    def ping(self, event: Ping) -> None:
        """Record the hearing, then stop the other."""
        super().ping(event)
        self.other.stop()


class Bounce(base.lib.events.Subscription, base.lib.events.Publisher):
    """Publishes a Ping on the board each time it hears one, as two Warding Bonds would."""

    def __init__(self, owner: base.lib.events.Subscriber, board: base.lib.events.Board) -> None:
        super().__init__(owner)
        self.board = board
        self.depths: list[int] = []

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> None:
        """Record how deep this Ping is, then bounce one back if it may go on."""
        self.depths.append(self.board.core.depth)
        bounced = Ping(event.answer)
        if self.may_go_on(self.board, bounced):
            self.publish(self.board, bounced)


class Breaks(base.lib.events.Subscription):
    """Raises an error when it hears a Ping."""

    def __init__(self, owner: base.lib.events.Subscriber, board: base.lib.events.Board) -> None:
        super().__init__(owner)
        self.board = board

    def start(self) -> None:
        self.listen(self.board, Ping, self.ping)

    def ping(self, event: Ping) -> None:
        """Raise."""
        raise RuntimeError(f"broken by {event}")


def new_board(nesting_limit: int) -> base.lib.events.Board:
    """A board on a core of its own."""
    core = base.lib.events.EventCore(nesting_limit, base.lib.events.rules_then_choices)
    return base.lib.events.Board(core, "test")


def test_only_listenings_for_the_kind_and_board_hear_an_event() -> None:
    """A Pong, and a Ping on another board, go unheard by a Ping listening."""
    board = new_board(5)
    other_board = base.lib.events.Board(board.core, "other")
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
def test_past_the_nesting_limit_each_bounce_asks_until_told_no(
    nesting_limit: int, answers: list[bool], depths: list[int]
) -> None:
    """Each Ping bounces another. Under the limit nobody is asked; at it, each bounce is asked."""
    board = new_board(nesting_limit)
    owner = base.lib.events.Subscriber()
    bounce = Bounce(owner, board)
    owner.add_subscription(bounce)
    answer = Answer(answers)
    base.lib.events.Publisher().publish(board, Ping(answer))
    assert bounce.depths == depths
    assert answer.asked == len(answers)


def test_depth_goes_back_down_when_a_listener_raises() -> None:
    board = new_board(5)
    owner = base.lib.events.Subscriber()
    owner.add_subscription(Breaks(owner, board))
    with pytest.raises(RuntimeError):
        base.lib.events.Publisher().publish(board, Ping(Answer([])))
    assert board.core.depth == 0
