"""The Clock: the one source of time, in fights and between them (base/docs/design/events.md,
section 3, "Time"). It moves time on in order, publishing each due thing as it reaches it, on its
own board, which lasts from one fight to the next."""

import dataclasses

import base.lib.event_kinds
import base.lib.events

# Seconds in a day, and in a fight's round
DAY = 24 * 60 * 60
ROUND = 6


@dataclasses.dataclass(slots=True, eq=False)
class Clock:
    """The time now, and the board where time passing is published.

    Fields:
        core: what makes the clock's board.
        dawn: the time of day the day starts, in seconds after midnight, as a data file sets it.
        now: the time it is, in seconds since midnight of the first day. Only pass_time moves it.
        board: where TimePasses and Dawn go. Anything that cares about time listens here.
    """

    core: dataclasses.InitVar[base.lib.events.EventCore]
    dawn: int
    now: int = 0
    board: base.lib.events.Board = dataclasses.field(init=False)

    def __post_init__(self, core: base.lib.events.EventCore) -> None:
        self.board = core.new_board("clock", "clock")

    def pass_time(self, seconds: int) -> None:
        """Move time on by this many seconds, in order: up to each dawn on the way, publishing
        TimePasses and then Dawn, and then up to the end, publishing TimePasses. So anything
        listening hears the day start at the right point, with the time before and after it.

        Arguments:
            seconds: how long passes, such as a round's 6 or a long rest's 8 hours.
        """
        end = self.now + seconds
        while self.next_dawn() <= end:
            self.move_to(self.next_dawn())
            self.board.publish(base.lib.event_kinds.Dawn(self.now))
        self.move_to(end)

    def next_dawn(self) -> int:
        """The time of the first dawn after now."""
        today = self.now - self.now % DAY + self.dawn
        return today if today > self.now else today + DAY

    def move_to(self, time: int) -> None:
        """Move now to time and publish how long passed, if any did."""
        if time > self.now:
            passed = time - self.now
            self.now = time
            self.board.publish(base.lib.event_kinds.TimePasses(passed, self.now))
