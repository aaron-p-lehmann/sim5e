"""Tests of a unit's move through a room (base/lib/unit.py's move and take_step, speed and
has_hit_points, watchers): what it pays, where it stops, and what it publishes on which boards."""

import pytest

import base.lib.effects
import base.lib.event_kinds
import base.lib.fight
import base.lib.movement
import base.lib.room
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.motion]

ALONG = base.lib.room.Facing.ALONG


def new_mover(
    difficult_terrain: frozenset[base.lib.room.Cube] = frozenset(),
    hidden_pits: frozenset[tuple[int, int]] = frozenset(),
) -> tuple[base.lib.room.Room, base.lib.unit.Unit, base.test.building.TestRecorder]:
    """A room with difficult terrain where a test says, and a Medium walker at (0, 0) with 30 feet
    to move and a 4 for falling damage, with a log of every publication. With hidden pits, the
    room has ground 2 cubes deep, the pits go down to its bottom, and the walker stands at 2."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    size = (10, 10, 4)
    depth = 2 if hidden_pits else 0
    room = base.test.building.new_room(
        core,
        size,
        solid=base.test.building.ground(size, depth, hidden_pits),
        difficult_terrain=difficult_terrain,
        hidden=frozenset((pit[0], pit[1], up) for pit in hidden_pits for up in range(depth)),
    )
    mover = base.test.building.new_unit(core, "mover", (4,))
    room.place(mover, (0, 0, depth), ALONG)
    mover.movement = base.lib.movement.Movement(30)
    return room, mover, log


@pytest.mark.parametrize(
    ("speeds", "expected"),
    [({"walking": 30}, 30), ({"walking": 10, "flying": 60}, 60), ({}, 0)],
)
def test_speed_is_the_fastest(speeds: dict[str, int], expected: int) -> None:
    unit = base.test.building.new_unit(base.test.building.new_core(), "unit", (), speeds=speeds)
    assert unit.speed() == expected


def test_has_hit_points_until_they_run_out() -> None:
    unit = base.test.building.new_unit(base.test.building.new_core(), "unit", ())
    assert unit.has_hit_points()
    unit.hit_points.lose(20)
    assert not unit.has_hit_points()


def test_take_step_publishes_leaving_then_entering_and_pays_the_cost() -> None:
    """Leaving on the mover's own board, then entering on the room's."""
    room, mover, log = new_mover()
    assert mover.take_step(room, (1, 1, 0), True)
    assert room.placement_of(mover).corner == (1, 1, 0)
    assert mover.movement.left == 25
    assert [(entry.board_id, type(entry.event).__name__) for entry in log.publications()] == [
        (mover.board.board_id, "LeavingCube"),
        (room.board.board_id, "EnteringCube"),
    ]


def test_take_step_tells_only_the_units_threatening_the_cubes_it_leaves() -> None:
    """The goblin next to the mover hears it leave; the one across the room doesn't."""
    room, mover, log = new_mover()
    near = base.test.building.new_unit(room.board.core, "near", (), side="monsters")
    far = base.test.building.new_unit(room.board.core, "far", (), side="monsters")
    room.place(near, (0, 1, 0), ALONG)
    room.place(far, (9, 9, 0), ALONG)
    mover.take_step(room, (1, 0, 0), True)
    assert log.kind_names(near.board) == ["LeavingCube"]
    assert log.kind_names(far.board) == []


def test_watchers_are_the_other_units_threatening_its_cubes_in_placing_order() -> None:
    """Units in reach, first placed first, and never the unit itself or one out of reach."""
    room, mover, _ = new_mover()
    units = {}
    for name, corner in [("second", (1, 1, 0)), ("far", (5, 5, 0)), ("third", (1, 0, 0))]:
        units[name] = base.test.building.new_unit(room.board.core, name, (), side="monsters")
        room.place(units[name], corner, ALONG)
    assert mover.watchers(room) == [units["second"], units["third"]]


def test_take_step_refuses_a_step_no_speed_allows() -> None:
    """Walking 10 feet and climbing 30: after two steps on the level, the walking speed is used
    up, and climbing is no help on the level, though 20 feet of movement are left."""
    room = base.test.building.new_room(base.test.building.new_core())
    mover = base.test.building.new_unit(
        room.board.core, "mover", (), speeds={"walking": 10, "climbing": 30}
    )
    room.place(mover, (0, 0, 0), ALONG)
    mover.movement = base.lib.movement.Movement(30)
    assert mover.take_step(room, (1, 0, 0), True)
    assert mover.take_step(room, (2, 0, 0), True)
    assert not mover.take_step(room, (3, 0, 0), True)
    assert mover.movement.left == 20


def test_take_step_refuses_a_step_it_cant_pay_for() -> None:
    room, mover, log = new_mover(difficult_terrain=frozenset({(1, 0, 0)}))
    mover.movement = base.lib.movement.Movement(5)
    assert not mover.take_step(room, (1, 0, 0), True)
    assert room.placement_of(mover).corner == (0, 0, 0)
    assert "LeavingCube" not in log.kind_names()


def test_take_step_stops_when_it_falls() -> None:
    room, mover, _ = new_mover(hidden_pits=frozenset({(1, 0)}))
    assert not mover.take_step(room, (1, 0, 2), True)
    assert room.placement_of(mover).corner == (1, 0, 0)
    assert mover.hit_points.current == 16


def test_move_walks_the_path_and_ends_with_move() -> None:
    """Three steps, the last diagonal, then the Move with what was walked."""
    room, mover, log = new_mover()
    mover.move(room, [(1, 0, 0), (2, 0, 0), (3, 1, 0)], True)
    assert room.placement_of(mover).corner == (3, 1, 0)
    assert mover.movement.left == 15
    assert log.kind_names()[-7:] == [
        "LeavingCube",
        "EnteringCube",
        "LeavingCube",
        "EnteringCube",
        "LeavingCube",
        "EnteringCube",
        "Move",
    ]
    move = log.publications()[-1].event
    assert isinstance(move, base.lib.event_kinds.Move)
    assert (move.walked, move.willing) == (((1, 0, 0), (2, 0, 0), (3, 1, 0)), True)


def test_move_stops_when_the_movement_runs_out() -> None:
    room, mover, _ = new_mover()
    mover.movement = base.lib.movement.Movement(10)
    mover.move(room, [(1, 0, 0), (2, 0, 0), (3, 0, 0)], True)
    assert room.placement_of(mover).corner == (2, 0, 0)


def test_move_stops_when_an_opportunity_attack_drops_the_mover() -> None:
    """The goblin's opportunity attack (a 20 and 8 damage twice, against 5 hit points) drops the
    mover while it's leaving (1, 0), so it never enters (2, 0)."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    room = base.test.building.new_room(core)
    mover = base.test.building.new_unit(core, "mover", (), hit_point_maximum=5)
    goblin = base.test.building.new_unit(core, "goblin", (20, 8, 8), side="monsters")
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [mover, goblin], room)
    room.place(mover, (1, 0, 0), ALONG)
    room.place(goblin, (0, 0, 0), ALONG)
    option = base.lib.effects.OpportunityAttack(fight, room)
    goblin.add_subscription(base.lib.effects.Reaction(goblin, [option]))
    mover.movement = base.lib.movement.Movement(30)
    mover.move(room, [(2, 0, 0), (3, 0, 0)], True)
    assert room.placement_of(mover).corner == (1, 0, 0)
    assert not mover.has_hit_points()
    assert log.kind_names(room.board)[-1:] == ["Move"]
    assert "EnteringCube" not in log.kind_names()


@pytest.mark.parametrize(
    ("speeds", "expected_flier", "expected_climber"),
    [
        ({"walking": 30}, False, False),
        ({"walking": 30, "flying": 60}, True, False),
        ({"walking": 30, "climbing": 30}, False, True),
    ],
)
def test_is_flier_and_is_climber_mean_those_speeds(
    speeds: dict[str, int], expected_flier: bool, expected_climber: bool
) -> None:
    """A flying speed makes a flier, a climbing speed a climber."""
    unit = base.test.building.new_unit(base.test.building.new_core(), "unit", (), speeds=speeds)
    assert (unit.is_flier(), unit.is_climber()) == (expected_flier, expected_climber)


def test_is_enemy_of_compares_sides() -> None:
    core = base.test.building.new_core()
    fighter = base.test.building.new_unit(core, "fighter", ())
    cleric = base.test.building.new_unit(core, "cleric", ())
    goblin = base.test.building.new_unit(core, "goblin", (), side="monsters")
    assert not fighter.is_enemy_of(cleric)
    assert fighter.is_enemy_of(goblin)


@pytest.mark.parametrize(
    ("other_side", "is_stopping", "unit_shares", "other_shares", "expected"),
    [
        ("party", False, False, False, True),
        ("party", True, False, False, False),
        ("monsters", False, False, False, False),
        ("monsters", True, True, False, True),
        ("party", False, False, True, False),
        ("monsters", True, True, True, True),
    ],
)
def test_can_share_with_lets_allies_pass_and_enters_occupied_cubes_in(
    other_side: str, is_stopping: bool, unit_shares: bool, other_shares: bool, expected: bool
) -> None:
    """Passing through an ally is allowed, stopping in anyone's space isn't, and a unit with
    enters_occupied_cubes can be in anyone's cube, while nobody without it can be in its own."""
    core = base.test.building.new_core()
    unit = base.test.building.new_unit(core, "unit", (), enters_occupied_cubes=unit_shares)
    other = base.test.building.new_unit(
        core, "other", (), side=other_side, enters_occupied_cubes=other_shares
    )
    assert unit.can_share_with(other, is_stopping) is expected
