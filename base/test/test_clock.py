"""Tests of base/lib/clock.py: time passing in order, dawn and watches."""

import pytest

import base.lib.clock
import base.lib.event_kinds
import base.test.building

pytestmark = [pytest.mark.clock]

# 6 in the morning, in seconds after midnight
SIX_IN_THE_MORNING = 6 * 60 * 60


def new_clock(
    now: int, watch_length: int = base.lib.clock.DAY
) -> tuple[base.lib.clock.Clock, base.test.building.TestRecorder]:
    """A clock with dawn at 6 in the morning, at this time, with a log of every publication. Its
    watches last a day unless watch_length says otherwise, so tests of dawn alone hear no watch."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    return base.lib.clock.Clock(core, SIX_IN_THE_MORNING, watch_length, now), log


def test_time_passing_before_dawn_publishes_only_time_passing() -> None:
    """From midnight, a round passes: one TimePasses of 6 seconds."""
    clock, log = new_clock(0)
    clock.pass_time(base.lib.clock.ROUND)
    assert log.kind_names() == ["TimePasses"]
    event = log.publications()[0].event
    assert isinstance(event, base.lib.event_kinds.TimePasses)
    assert (event.seconds, event.now) == (6, 6)
    assert clock.now == 6


def test_dawn_comes_at_its_time_between_the_time_before_and_after() -> None:
    """From 4 in the morning, 8 hours pass: 2 hours, then dawn at 6, then 6 hours."""
    four = 4 * 60 * 60
    clock, log = new_clock(four)
    clock.pass_time(8 * 60 * 60)
    events = [entry.event for entry in log.publications()]
    assert log.kind_names() == ["TimePasses", "Dawn", "TimePasses"]
    assert events == [
        base.lib.event_kinds.TimePasses(2 * 60 * 60, SIX_IN_THE_MORNING),
        base.lib.event_kinds.Dawn(SIX_IN_THE_MORNING),
        base.lib.event_kinds.TimePasses(6 * 60 * 60, SIX_IN_THE_MORNING + 6 * 60 * 60),
    ]


@pytest.mark.parametrize(
    ("now", "seconds", "dawns"),
    [
        # Two whole days from midnight cross two dawns
        (0, 2 * base.lib.clock.DAY, 2),
        # Starting at dawn, that dawn has already happened; the next is a day on
        (SIX_IN_THE_MORNING, base.lib.clock.DAY - 1, 0),
        # Ending exactly at dawn reaches it
        (0, SIX_IN_THE_MORNING, 1),
        # No time passing publishes nothing
        (0, 0, 0),
    ],
)
def test_each_dawn_passed_is_published_once(now: int, seconds: int, dawns: int) -> None:
    """However long passes, each dawn on the way is published once, and now ends at the end."""
    clock, log = new_clock(now)
    clock.pass_time(seconds)
    assert log.kind_names().count("Dawn") == dawns
    assert clock.now == now + seconds


def test_a_watch_starts_each_time_the_last_ends() -> None:
    """With hour-long watches, from midnight, 3 hours pass: a watch starts at 1, 2 and 3."""
    clock, log = new_clock(0, base.lib.clock.HOUR)
    clock.pass_time(3 * base.lib.clock.HOUR)
    watches = [
        entry.event
        for entry in log.publications()
        if isinstance(entry.event, base.lib.event_kinds.Watch)
    ]
    hour = base.lib.clock.HOUR
    assert watches == [
        base.lib.event_kinds.Watch(hour, hour),
        base.lib.event_kinds.Watch(2 * hour, hour),
        base.lib.event_kinds.Watch(3 * hour, hour),
    ]


def test_a_dawn_and_a_watch_at_one_time_come_dawn_first() -> None:
    """With hour-long watches from midnight, one starts at 6, just as dawn comes."""
    clock, log = new_clock(5 * base.lib.clock.HOUR, base.lib.clock.HOUR)
    clock.pass_time(base.lib.clock.HOUR)
    assert log.kind_names() == ["TimePasses", "Dawn", "Watch"]


def test_a_rest_starting_a_watch_lines_the_watches_up_with_it() -> None:
    """Half an hour into an hour-long watch, a rest starts 2-hour watches: the next is 2 hours on,
    not at the hour."""
    hour = base.lib.clock.HOUR
    clock, log = new_clock(0, hour)
    clock.pass_time(hour // 2)
    clock.start_watch(2 * hour)
    clock.pass_time(2 * hour)
    watches = [
        entry.event
        for entry in log.publications()
        if isinstance(entry.event, base.lib.event_kinds.Watch)
    ]
    assert watches == [
        base.lib.event_kinds.Watch(hour // 2, 2 * hour),
        base.lib.event_kinds.Watch(hour // 2 + 2 * hour, 2 * hour),
    ]
