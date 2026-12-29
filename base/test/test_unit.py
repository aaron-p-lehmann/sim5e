"""Tests of base/lib/unit.py's HitPoints. A unit's attacks and saving throws are tested through
their events, in test_attacks.py."""

import pytest

import base.lib.unit

pytestmark = [pytest.mark.attacks]


@pytest.mark.parametrize(
    ("current", "temporary", "amount", "expected_current", "expected_temporary"),
    [(20, 5, 3, 20, 2), (20, 5, 8, 17, 0), (4, 0, 9, 0, 0)],
)
def test_hit_points_lose_temporary_first_and_stop_at_zero(
    current: int, temporary: int, amount: int, expected_current: int, expected_temporary: int
) -> None:
    hit_points = base.lib.unit.HitPoints(current, temporary)
    hit_points.lose(amount)
    assert (hit_points.current, hit_points.temporary) == (expected_current, expected_temporary)
