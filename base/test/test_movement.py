"""Tests of base/lib/movement.py: the count of feet a unit has moved, where its movement stands
this turn, and the rules for switching between speeds, the book's and Echo House's."""

import dataclasses

import pytest

import base.lib.movement

pytestmark = [pytest.mark.motion]

SHARED = base.lib.movement.BOOK_RULES
SEPARATE = base.lib.movement.MovementRules(speeds_share_feet=False)


@dataclasses.dataclass(frozen=True)
class WalksAndFlies:
    """A unit's speeds: 40 feet of walking and 10 of flying."""

    speeds: frozendict[str, int] = frozendict({"walking": 40, "flying": 10})
    fastest: int = 40


SPEEDS = WalksAndFlies()


def moved_by(by_speed: dict[str, int]) -> base.lib.movement.Moved:
    """A count of these feet by each speed, with their total."""
    return base.lib.movement.Moved(sum(by_speed.values()), frozendict(by_speed))


def test_moved_after_adds_the_step_to_the_total_and_its_speed() -> None:
    moved = base.lib.movement.Moved().after("walking", 10).after("flying", 5)
    assert moved == base.lib.movement.Moved(15, frozendict({"walking": 10, "flying": 5}))


def test_movement_after_takes_the_step_off_whats_left() -> None:
    movement = base.lib.movement.Movement(30).after("walking", 10)
    assert movement.left == 20
    assert movement.moved.by_speed == {"walking": 10}


@pytest.mark.parametrize(
    ("rules", "moved", "speed", "expected"),
    [
        (SHARED, base.lib.movement.Moved(5, frozendict({"walking": 5})), "flying", True),
        (SHARED, base.lib.movement.Moved(20, frozendict({"walking": 20})), "flying", False),
        (SEPARATE, base.lib.movement.Moved(20, frozendict({"walking": 20})), "flying", True),
        (SEPARATE, moved_by({"walking": 35, "flying": 5}), "flying", False),
        (SEPARATE, base.lib.movement.Moved(0), "climbing", False),
    ],
)
def test_allows_checks_the_speed_and_the_fastest(
    rules: base.lib.movement.MovementRules,
    moved: base.lib.movement.Moved,
    speed: str,
    expected: bool,
) -> None:
    """Shared feet count every foot against the speed; separate feet count only the speed's own,
    but the whole move still stops at the fastest speed; and a speed the unit lacks allows
    nothing."""
    assert rules.allows(SPEEDS, moved, speed, 5) is expected


@pytest.mark.parametrize(
    ("rules", "allowed", "expected"),
    [
        (SHARED, [(10, "walking"), (5, "flying")], (5, "flying")),
        (SHARED, [(5, "walking"), (5, "flying")], (5, "walking")),
        (SEPARATE, [(10, "walking"), (5, "flying")], (10, "walking")),
        (SHARED, [], None),
        (SEPARATE, [], None),
    ],
)
def test_choose_takes_the_cheapest_when_feet_are_shared_and_the_first_otherwise(
    rules: base.lib.movement.MovementRules,
    allowed: list[tuple[int, str]],
    expected: tuple[int, str] | None,
) -> None:
    """Cheapest first when feet are shared, the first on a tie; the first in the Room's order
    otherwise, so walking comes before flying; and nothing from nothing."""
    assert rules.choose(allowed) == expected


def test_remembered_is_nothing_when_feet_are_shared_and_each_speeds_feet_otherwise() -> None:
    moved = base.lib.movement.Moved(15, frozendict({"walking": 10, "flying": 5}))
    assert not SHARED.remembered(moved)
    assert SEPARATE.remembered(moved) == (("flying", 5), ("walking", 10))
