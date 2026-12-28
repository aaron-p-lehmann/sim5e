"""The event core: boards, publishers, subscribers and subscriptions (base/docs/design/events.md,
section 2). It knows nothing of units or 5e; base.lib.event_kinds holds the kinds of event."""

import abc
import collections.abc
import dataclasses
import typing


class NestingDecider(typing.Protocol):  # pylint: disable=too-few-public-methods
    """Whoever is asked whether an event may go on past the nesting limit: a unit's controller."""

    __slots__ = ()

    def should_go_on_past_nesting_limit(self, event: "Event") -> bool:
        """True to let the event happen, False to stop it."""


class Event(abc.ABC):  # pylint: disable=too-few-public-methods
    """Something that happens. Each kind of event is a subclass, in base.lib.event_kinds.

    No slots of its own, so a subclass dataclass with slots takes no attributes beyond its fields.
    """

    __slots__ = ()

    @abc.abstractmethod
    def decider(self) -> NestingDecider:
        """Who is asked, past the nesting limit, whether this event goes on: the controller of
        the unit it would affect."""


@dataclasses.dataclass(frozen=True)
class Listening:
    """One subscription listening for one kind of event on one board. Its handler returns whether
    to go on listening after this event."""

    subscription: "Subscription"
    kind: type[Event]
    handler: collections.abc.Callable[[typing.Any], bool]


# Whoever picks the order of the listenings that hear one event: given the event and the
# listenings, it gives them back in the order they hear it.
type OrderChooser = collections.abc.Callable[[Event, list[Listening]], list[Listening]]


def rules_then_choices(  # pylint: disable=unused-argument
    event: Event, listenings: list[Listening]
) -> list[Listening]:
    """The order outside a fight: rules that need no choice first, then choices, each in the order
    they started listening."""
    rules = [listening for listening in listenings if not listening.subscription.is_choice]
    choices = [listening for listening in listenings if listening.subscription.is_choice]
    return rules + choices


class PublicationRecorder(typing.Protocol):  # pylint: disable=too-few-public-methods
    """Whatever the core tells of each publication, such as the event log."""

    __slots__ = ()

    def record(self, board: "Board", event: Event, depth: int) -> None:
        """Note that event was published on board, depth events deep."""


@dataclasses.dataclass(slots=True)
class EventCore:
    """What every board shares: who orders an event's listenings, how deep events may nest, and
    the boards themselves, by id.

    nesting_limit is how many events may be under way at once (one inside another) before a new
    one has to ask its decider whether to go on. depth is how many are under way now. recorder,
    when there is one, is told of every publication on every board. boards holds each board by
    its id, and made counts the boards made of each kind and name, so ids never repeat.
    """

    nesting_limit: int
    order_chooser: OrderChooser
    recorder: PublicationRecorder | None = None
    depth: int = 0
    boards: dict[str, "Board"] = dataclasses.field(default_factory=dict, init=False)
    made: dict[str, int] = dataclasses.field(default_factory=dict, init=False)

    def new_board(self, kind: str, name: str) -> "Board":
        """A new board, held under an id made of its kind, its name and a count, such as
        unit:goblin-2. The count goes up for each board of that kind and name, and never repeats.

        Arguments:
            kind: what the board belongs to: a unit, a fight, a room or the clock.
            name: whose board it is, such as the unit's name.
        """
        key = f"{kind}:{name}"
        self.made[key] = self.made.get(key, 0) + 1
        board = Board(self, f"{key}-{self.made[key]}")
        self.boards[board.board_id] = board
        return board

    def board(self, board_id: str) -> "Board":
        """The board with this id. Raises KeyError if there's none, as after it's removed."""
        return self.boards[board_id]

    def remove_board(self, board: "Board") -> None:
        """Take the board out of the registry and stop every listening on it, as when its unit
        leaves the encounter."""
        for listening in list(board.listenings):
            listening.subscription.stop_hearing(board, listening)
        del self.boards[board.board_id]


@dataclasses.dataclass(slots=True, eq=False)
class Board:
    """Where events are published and heard. Each unit, fight, room and clock has its own, made
    with EventCore.new_board, which gives it its board_id.

    listenings are what hear its events, in the order they started; handling are those whose
    handler is running now, which hear nothing more until it returns.
    """

    core: EventCore
    board_id: str
    listenings: list[Listening] = dataclasses.field(default_factory=list, init=False)
    handling: set[Listening] = dataclasses.field(default_factory=set, init=False)

    def listen(self, listening: Listening) -> None:
        """Start delivering events of the listening's kind to it."""
        self.listenings.append(listening)

    def stop_listening(self, listening: Listening) -> None:
        """Stop delivering events to the listening."""
        self.listenings.remove(listening)

    def deliver(self, event: Event) -> None:
        """Give the event to each listening for its kind, in the order the core's order chooser
        picks.

        While a listening's handler runs, the listening is out of this board's deliveries, so it
        doesn't hear what its own handling publishes here. Afterwards it goes on listening, in its
        old place, only if the handler returned True. A listening that stops while the event is
        being delivered doesn't hear it.
        """
        hearing = [
            listening
            for listening in self.listenings
            if listening.kind is type(event) and listening not in self.handling
        ]
        for listening in self.core.order_chooser(event, hearing):
            if listening in self.listenings:
                self.handling.add(listening)
                try:
                    goes_on = listening.handler(event)
                finally:
                    self.handling.discard(listening)
                if not goes_on and listening in self.listenings:
                    listening.subscription.stop_hearing(self, listening)


class Publisher:
    """Something that publishes events: a unit, a fight, a room, the clock or an effect."""

    __slots__ = ()

    def may_go_on(self, board: Board, event: Event) -> bool:
        """Whether something that starts with this event may happen. Under the nesting limit it
        always may; at the limit the event's decider is asked. An action asks once, with its first
        event (a pair's modifiers event), so one bounce is one question."""
        core = board.core
        if core.depth < core.nesting_limit:
            result = True
        else:
            result = event.decider().should_go_on_past_nesting_limit(event)
        return result

    def publish(self, board: Board, event: Event) -> None:
        """Deliver the event on the board, counting it as under way while it's delivered, so
        events its listeners publish count as nested inside it."""
        board.core.depth += 1
        if board.core.recorder is not None:
            board.core.recorder.record(board, event, board.core.depth)
        try:
            board.deliver(event)
        finally:
            board.core.depth -= 1


@dataclasses.dataclass(slots=True, eq=False)
class Subscriber:
    """Something that holds subscriptions: a unit's conditions and features, or an event log."""

    subscriptions: list["Subscription"] = dataclasses.field(default_factory=list, init=False)

    def add_subscription(self, subscription: "Subscription") -> None:
        """Hold the subscription and start it listening."""
        self.subscriptions.append(subscription)
        subscription.start()

    def remove_subscription(self, subscription: "Subscription") -> None:
        """Stop the subscription listening and let it go."""
        subscription.stop_listening()
        self.subscriptions.remove(subscription)


class Subscription(abc.ABC):
    """Something that listens for events: a condition, a spell's effect, a feature, a reaction.

    A subclass has a method for each kind of event it listens for, and says in start() which
    boards and kinds those are. is_choice marks a subscription whose response is its owner's
    choice (a reaction); the order chooser can put choices after rules.
    """

    is_choice: typing.ClassVar[bool] = False

    def __init__(self, owner: Subscriber) -> None:
        self.owner = owner
        self.listening_on: list[tuple[Board, Listening]] = []

    @abc.abstractmethod
    def start(self) -> None:
        """Start listening, with listen() for each board and kind."""

    def listen[Kind: Event](
        self, board: Board, kind: type[Kind], handler: collections.abc.Callable[[Kind], bool]
    ) -> None:
        """Have handler hear each event of this kind on this board, until it returns False or
        stop() is called.

        Arguments:
            board: whose events to hear: a unit's, the fight's, or another board.
            kind: which kind of event to hear. Only that exact kind is delivered, and mypy checks
                that handler takes it.
            handler: the subscription's method for that kind, called with each event. It returns
                whether to go on hearing them, so a one-shot rule returns False.
        """
        listening = Listening(self, kind, handler)
        board.listen(listening)
        self.listening_on.append((board, listening))

    def stop(self) -> None:
        """End this subscription: its owner lets it go, and it stops listening."""
        self.owner.remove_subscription(self)

    def stop_hearing(self, board: Board, listening: Listening) -> None:
        """Stop this one listening, leaving the subscription's others."""
        board.stop_listening(listening)
        self.listening_on.remove((board, listening))

    def stop_listening(self) -> None:
        """Stop listening everywhere."""
        for board, listening in self.listening_on:
            board.stop_listening(listening)
        self.listening_on.clear()
