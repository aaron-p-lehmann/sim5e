"""The Clock: the one source of time, in fights and between them (base/docs/design/events.md,
section 3, "Time"). It moves time on in order, publishing each due thing (dawn, a watch) as it
reaches it, on its own board, which lasts from one fight to the next."""

import dataclasses

import base.lib.event_kinds
import base.lib.events

# Seconds in a day, an hour, and a fight's round
DAY = 24 * 60 * 60
HOUR = 60 * 60
ROUND = 6


@dataclasses.dataclass(slots=True, eq=False)
class Clock:
    """The time now, when the next watch starts, and the board where time passing is published.

    Fields:
        core: what makes the clock's board.
        dawn: the time of day the day starts, in seconds after midnight, as a data file sets it.
        watch_length: how long a watch lasts, in seconds: a short rest's length outside a rest
            (an hour by the book), as a data file sets it.
        now: the time it is, in seconds since midnight of the first day. Only pass_time moves it.
        next_dawn: when the next dawn is: the first after the clock starts, then a day later
            each time.
        next_watch: when the next watch starts. A watch starts when the clock does, and each one
            starts the next when it ends.
        board: where TimePasses, Dawn and Watch go. Anything that cares about time listens here.
    """

    core: dataclasses.InitVar[base.lib.events.EventCore]
    dawn: int
    watch_length: int
    now: int = 0
    next_dawn: int = dataclasses.field(init=False)
    next_watch: int = dataclasses.field(init=False)
    board: base.lib.events.Board = dataclasses.field(init=False)

    def __post_init__(self, core: base.lib.events.EventCore) -> None:
        self.board = core.new_board("clock", "clock")
        today = self.now - self.now % DAY + self.dawn
        self.next_dawn = today if today > self.now else today + DAY
        self.next_watch = self.now + self.watch_length

    def pass_time(self, seconds: int) -> None:
        """Move time on by this many seconds, in order: up to each due time on the way (a dawn or
        a watch), publishing TimePasses and then what's due, and then up to the end, publishing
        TimePasses. So anything listening hears each at the right point, with the time before and
        after it. When a dawn and a watch fall at the same time, the dawn comes first.

        Arguments:
            seconds: how long passes, such as a round's 6 or a long rest's 8 hours.
        """
        end = self.now + seconds
        while min(self.next_dawn, self.next_watch) <= end:
            self.move_to(min(self.next_dawn, self.next_watch))
            if self.next_dawn == self.now:
                self.next_dawn += DAY
                self.board.publish(base.lib.event_kinds.Dawn(self.now))
            if self.next_watch == self.now:
                self.start_watch(self.watch_length)
        self.move_to(end)

    def start_watch(self, length: int) -> None:
        """Start a watch now, of this length, and publish it. The clock starts each watch when the
        last ends; a rest starts one when it begins, with its own watches' length (the rest's
        length shared among the characters on watch), so its watches line up with it.

        Arguments:
            length: how long this watch lasts, and each after it, in seconds.
        """
        self.watch_length = length
        self.next_watch = self.now + length
        self.board.publish(base.lib.event_kinds.Watch(self.now, length))

    def move_to(self, time: int) -> None:
        """Move now to time and publish how long passed, if any did."""
        if time > self.now:
            passed = time - self.now
            self.now = time
            self.board.publish(base.lib.event_kinds.TimePasses(passed, self.now))
