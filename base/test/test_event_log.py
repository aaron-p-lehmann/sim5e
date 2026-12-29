"""Tests of base/lib/event_log.py's copies of events."""

import dataclasses

import base.lib.event_log
import base.lib.unit
import base.test.building


@dataclasses.dataclass(frozen=True, slots=True)
class Gathered:
    """Something an event might carry: a unit it names, and values rules gather into."""

    unit: base.lib.unit.Unit
    amounts: list[int]
    by_name: dict[str, list[int]]
    reasons: set[str]


def test_a_copy_keeps_the_values_but_names_the_same_unit() -> None:
    """Changing the original's lists, dictionary and set leaves the copy as it was, and the copy
    names the very same unit."""
    core = base.test.building.new_core(base.test.building.TestRecorder())
    unit = base.test.building.new_unit(core, "unit", [])
    original = Gathered(unit, [1], {"fire": [2]}, {"bless"})
    copy = base.lib.event_log.copy_values(original)
    original.amounts.append(3)
    original.by_name["fire"].append(4)
    original.reasons.add("shield")
    assert copy == Gathered(unit, [1], {"fire": [2]}, {"bless"})
    assert copy.unit is unit
