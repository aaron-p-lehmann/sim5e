"""Tests of Echo House's movement rules (echo/lib/movement.py), by a crossing the book's rule
can't make in one turn."""

import pytest

import base.lib.movement
import base.lib.room
import base.test.building
import echo.lib.movement

pytestmark = [pytest.mark.motion]


@pytest.mark.parametrize(
    ("rules", "expected"),
    [(echo.lib.movement.RULES, (5, "flying")), (base.lib.movement.BOOK_RULES, None)],
)
def test_a_unit_can_fly_after_walking_further_than_its_flying_speed(
    rules: base.lib.movement.MovementRules, expected: tuple[int, str] | None
) -> None:
    """40 feet of walking and 10 of flying, out over a pit after walking 20 feet: in Echo House
    it flies on; by the book, its flying is 10 less 20, so it can't."""
    room = base.test.building.new_room(base.test.building.new_core(), rules=rules)
    unit = base.test.building.new_unit(
        room.board.core, "unit", (), speeds={"walking": 40, "flying": 10}
    )
    room.place(unit, (1, 1, 1), base.lib.room.Facing.ACROSS)
    moved = base.lib.movement.Moved(20, frozendict({"walking": 20}))
    start = ((1, 1, 1), base.lib.room.Facing.ACROSS)
    end = ((2, 1, 1), base.lib.room.Facing.ACROSS)
    assert room.step(unit, start, end, moved) == expected
