"""The event core: boards, publishers, subscribers and subscriptions (base/docs/design/events.md,
section 2). It knows nothing of units or 5e; base.lib.event_kinds holds the kinds of event."""

import abc
import collections.abc
import dataclasses
import typing


# A plain class with no methods, which pylint counts as too few; a dataclass base would make every
# kind frozen or every kind changeable, and a Protocol with nothing in it would match any object.
class Event:  # pylint: disable=too-few-public-methods
    """Something that happens. Each kind of event is a subclass, in base.lib.event_kinds.

    A kind is a frozen dataclass when it only says what happened, and a slotted one when rules
    hearing it set a result on it (Silvery Barbs asking for a reroll). Event itself is a plain
    class, since Python refuses a frozen dataclass and a changeable one with one dataclass base.
    Its slots are empty, so a slotted kind takes no attributes beyond its own.
    """

    __slots__ = ()


@dataclasses.dataclass(frozen=True)
class Listening:
    """One subscription listening for one kind of event on one board. Its handler returns whether
    to go on listening after this event."""

    subscription: "Subscription[Subscriber]"
    kind: type[Event]
    handler: collections.abc.Callable[[typing.Any], bool]


# Whoever picks the order of the listenings that hear one event: given the event and the
# listenings, it gives them back in the order they hear it.
type OrderChooser = collections.abc.Callable[[Event, list[Listening]], list[Listening]]


def rules_then_choices(  # pylint: disable=unused-argument
    event: Event, listenings: list[Listening]
) -> list[Listening]:
    """The order outside a fight: rules that need no choice first, then choices. The order inside
    each group isn't promised, and nothing should rely on it."""
    rules, choices = rules_and_choices(listenings)
    return rules + choices


def rules_and_choices(listenings: list[Listening]) -> tuple[list[Listening], list[Listening]]:
    """The listenings split in two, rules that need no choice and choices (reactions), each in the
    order given. Every order chooser starts from this split."""
    rules = [listening for listening in listenings if not listening.subscription.is_choice]
    choices = [listening for listening in listenings if listening.subscription.is_choice]
    return rules, choices


class Recorder(typing.Protocol):
    """Whatever the core tells of what happens on its boards, such as the event log: each
    publication, each listening that starts or stops, and each time a listening hears an event.
    Each method can read how deep events are nested from board.core.depth."""

    __slots__ = ()

    def record_publication(self, board: "Board", event: Event) -> None:
        """Note that event was published on board."""

    def record_start(self, board: "Board", listening: Listening, is_held: bool) -> None:
        """Note that listening started listening on board.

        Arguments:
            is_held: whether the board was delivering, so the listening waits until that delivery
                ends before it hears anything.
        """

    def record_stop(self, board: "Board", listening: Listening) -> None:
        """Note that listening stopped listening on board, whether or not it heard anything."""

    def record_hearing(
        self, board: "Board", listening: Listening, event: Event, goes_on: bool
    ) -> None:
        """Note that listening heard event on board.

        Arguments:
            goes_on: what the handler returned: whether the listening goes on listening.
        """


@dataclasses.dataclass(slots=True, eq=False)
class NoRecorder(Recorder):
    """The recorder of a core that keeps no log: it notes nothing."""

    def record_publication(self, board: "Board", event: Event) -> None:
        """Note nothing."""

    def record_start(self, board: "Board", listening: Listening, is_held: bool) -> None:
        """Note nothing."""

    def record_stop(self, board: "Board", listening: Listening) -> None:
        """Note nothing."""

    def record_hearing(
        self, board: "Board", listening: Listening, event: Event, goes_on: bool
    ) -> None:
        """Note nothing."""


@dataclasses.dataclass(slots=True)
class EventCore:
    """What every board shares: who orders an event's listenings, how deep events are nested, and
    the boards themselves, by id.

    depth is how many events are under way now, one inside another. recorder is told of
    everything that happens on every board; a NoRecorder notes nothing. boards holds each board
    by its id, and made counts the boards made of each kind and name, so ids never repeat.

    There's no limit on nesting. A listening never hears an event while its own handler runs, and
    a listening added to a board mid-delivery waits until that delivery ends, so a chain of
    events can't come back to a listening already in it.
    """

    order_chooser: OrderChooser
    recorder: Recorder = dataclasses.field(default_factory=NoRecorder)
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
        for listening in board.listenings + board.held:
            listening.subscription.stop_hearing(board, listening)
        del self.boards[board.board_id]


@dataclasses.dataclass(slots=True, eq=False)
class Board:
    """Where events are published and heard. Each unit, fight, room and clock has its own, made
    with EventCore.new_board, which gives it its board_id.

    listenings are what hear its events, in the order they started; handling are those whose
    handler is running now, which hear nothing more until it returns. held are listenings added
    while the board is delivering, which join listenings once delivering, the count of
    deliveries under way here (one can be inside another), is back to 0.
    """

    core: EventCore
    board_id: str
    listenings: list[Listening] = dataclasses.field(default_factory=list, init=False)
    handling: set[Listening] = dataclasses.field(default_factory=set, init=False)
    held: list[Listening] = dataclasses.field(default_factory=list, init=False)
    delivering: int = dataclasses.field(default=0, init=False)

    def listen(self, listening: Listening) -> None:
        """Start delivering events of the listening's kind to it: now, or once the board's
        deliveries under way have ended."""
        if self.delivering:
            self.held.append(listening)
        else:
            self.listenings.append(listening)
        self.core.recorder.record_start(self, listening, bool(self.delivering))

    def stop_listening(self, listening: Listening) -> None:
        """Stop delivering events to the listening, or drop it if it's still held."""
        if listening in self.held:
            self.held.remove(listening)
        else:
            self.listenings.remove(listening)
        self.core.recorder.record_stop(self, listening)

    def publish(self, event: Event) -> None:
        """Deliver the event here, counting it as under way while it's delivered, so events its
        listeners publish count as nested inside it."""
        self.core.depth += 1
        self.core.recorder.record_publication(self, event)
        try:
            self.deliver(event)
        finally:
            self.core.depth -= 1

    def deliver(self, event: Event) -> None:
        """Give the event to each listening for its kind, in the order the core's order chooser
        picks.

        While a listening's handler runs, the listening is out of this board's deliveries, so it
        doesn't hear what its own handling publishes here. Afterwards it goes on listening, in its
        old place, only if the handler returned True. A listening that stops while the event is
        being delivered doesn't hear it, and one added meanwhile is held until the board's last
        delivery under way ends.
        """
        hearing = [
            listening
            for listening in self.listenings
            if listening.kind is type(event) and listening not in self.handling
        ]
        self.delivering += 1
        try:
            for listening in self.core.order_chooser(event, hearing):
                if listening in self.listenings:
                    self.hear(listening, event)
        finally:
            self.delivering -= 1
            if not self.delivering:
                self.listenings.extend(self.held)
                self.held.clear()

    def hear(self, listening: Listening, event: Event) -> None:
        """Call the listening's handler with the event, keeping it out of this board's deliveries
        while it runs, and stop it if the handler returns False."""
        self.handling.add(listening)
        try:
            goes_on = listening.handler(event)
        finally:
            self.handling.discard(listening)
        self.core.recorder.record_hearing(self, listening, event, goes_on)
        if not goes_on and listening in self.listenings:
            listening.subscription.stop_hearing(self, listening)


@dataclasses.dataclass(slots=True, eq=False)
class Subscriber:
    """Something that holds subscriptions: a unit's conditions and features, or an event log."""

    subscriptions: list["Subscription[Subscriber]"] = dataclasses.field(
        default_factory=list, init=False
    )

    def __deepcopy__(self, memo: dict[int, object]) -> typing.Self:
        """Itself, not a copy: an event only names a subscriber, such as a unit, so a copy of the
        event (as the event log keeps) names the very same one."""
        return self

    def add_subscription(self, subscription: "Subscription[Subscriber]") -> None:
        """Hold the subscription and start it listening."""
        self.subscriptions.append(subscription)
        subscription.start()

    def remove_subscription(self, subscription: "Subscription[Subscriber]") -> None:
        """Stop the subscription listening and let it go."""
        subscription.stop_listening()
        self.subscriptions.remove(subscription)


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Subscription[Owner: Subscriber](abc.ABC):
    """Something that listens for events: a condition, a spell's effect, a feature, a reaction.

    A subclass has a method for each kind of event it listens for, and says in start() which
    boards and kinds those are. is_choice marks a subscription whose response is its owner's
    choice (a reaction); the order chooser can put choices after rules. Each subscription is
    frozen, so nothing is set on it after it's made; listening_on, the boards and listenings it
    has, changes in place as it starts and stops listening.

    Fields:
        owner: who holds the subscription, such as the caster of a spell or the rogue with
            Uncanny Dodge. Each subclass names the kind of owner, so its methods can use the
            owner's own attributes, like a unit's board.
    """

    is_choice: typing.ClassVar[bool] = False

    owner: Owner
    listening_on: list[tuple[Board, Listening]] = dataclasses.field(
        default_factory=list, init=False
    )

    def __deepcopy__(self, memo: dict[int, object]) -> typing.Self:
        """Itself, not a copy, as for a Subscriber: an event can name the subscription that gave
        it something, such as advantage, and a copy of the event names the very same one."""
        return self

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
