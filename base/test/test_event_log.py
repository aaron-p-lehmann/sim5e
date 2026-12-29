"""Tests of how the event log copies events: a subscriber an event names isn't copied
(base/lib/events.py, Subscriber.__deepcopy__)."""

import copy
import dataclasses

import pytest

import base.lib.events

pytestmark = [pytest.mark.events]


@dataclasses.dataclass(frozen=True, slots=True)
class Gathered:
    """Something an event might carry: a subscriber it names, such as a unit, and values rules
    gather into."""

    subscriber: base.lib.events.Subscriber
    amounts: list[int]
    by_name: dict[str, list[int]]
    reasons: set[str]


def test_a_copy_keeps_the_values_but_names_the_same_subscriber() -> None:
    """Changing the original's lists, dictionary and set leaves the copy as it was, and the copy
    names the very same subscriber."""
    subscriber = base.lib.events.Subscriber()
    original = Gathered(subscriber, [1], {"fire": [2]}, {"bless"})
    copied = copy.deepcopy(original)
    original.amounts.append(3)
    original.by_name["fire"].append(4)
    original.reasons.add("shield")
    assert copied == Gathered(subscriber, [1], {"fire": [2]}, {"bless"})
    assert copied.subscriber is subscriber
