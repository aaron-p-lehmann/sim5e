"""Tests of base/lib/clock.py: time passing in order, and dawn."""

import pytest

import base.lib.clock
import base.lib.event_kinds
import base.test.building

pytestmark = [pytest.mark.clock]

# 6 in the morning, in seconds after midnight
SIX_IN_THE_MORNING = 6 * 60 * 60


def new_clock(now: int) -> tuple[base.lib.clock.Clock, base.test.building.TestRecorder]:
    """A clock with dawn at 6 in the morning, at this time, with a log of every publication."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    return base.lib.clock.Clock(core, SIX_IN_THE_MORNING, now), log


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
