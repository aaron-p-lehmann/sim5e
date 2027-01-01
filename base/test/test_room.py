"""Tests of base/lib/room.py: boxes, distance, the Room's two maps, who can enter where, what a
step costs, the path search, and falling. A unit's whole move is tested in test_motion.py."""

import dataclasses

import pytest

import base.lib.damage
import base.lib.effects
import base.lib.event_kinds
import base.lib.events
import base.lib.room
import base.lib.unit
import base.test.building
import base.test.stand_ins

pytestmark = [pytest.mark.rooms]

ALONG = base.lib.room.Facing.ALONG
ACROSS = base.lib.room.Facing.ACROSS
# A box like a Medium wolf's under a house rule: 1 by 2 cubes on the floor, 1 high
LENGTHWISE = base.lib.room.Body(1, 2, 1)


@pytest.mark.parametrize(
    ("body", "facing", "expected"),
    [
        (base.lib.room.Body(1, 1, 1), ALONG, {(2, 3, 0)}),
        (base.lib.room.Body(1, 1, 2), ALONG, {(2, 3, 0), (2, 3, 1)}),
        (LENGTHWISE, ALONG, {(2, 3, 0), (2, 4, 0)}),
        (LENGTHWISE, ACROSS, {(2, 3, 0), (3, 3, 0)}),
        (
            base.lib.room.Body(2, 2, 1),
            ALONG,
            {(2, 3, 0), (3, 3, 0), (2, 4, 0), (3, 4, 0)},
        ),
    ],
)
def test_box_at_takes_up_width_length_and_height_from_its_corner(
    body: base.lib.room.Body, facing: base.lib.room.Facing, expected: set[base.lib.room.Cube]
) -> None:
    """A box spreads from its corner: its width, length and height in cubes, the long side along
    or across."""
    assert base.lib.room.box_at((2, 3, 0), body, facing) == expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ({(0, 0, 0)}, {(0, 0, 0)}, 0),
        ({(0, 0, 0)}, {(1, 1, 0)}, 5),
        ({(0, 0, 0)}, {(3, 1, 0)}, 15),
        ({(0, 0, 0)}, {(0, 0, 2)}, 10),
        ({(0, 0, 0), (0, 0, 1)}, {(0, 1, 2)}, 5),
        ({(0, 0, 0), (1, 0, 0)}, {(4, 0, 0)}, 15),
    ],
)
def test_distance_between_counts_the_largest_gap_between_nearest_cubes(
    first: set[base.lib.room.Cube], second: set[base.lib.room.Cube], expected: int
) -> None:
    """Every cube is 5 feet, diagonals included; boxes next to each other are 5 feet apart, and a
    tall box is measured from its nearest cube, so a flier over its top is in reach."""
    assert base.lib.room.distance_between(frozenset(first), frozenset(second)) == expected


@pytest.mark.parametrize(
    ("end", "facing", "expected"),
    [
        ((3, 0, 0), ALONG, ACROSS),
        ((0, 3, 0), ACROSS, ALONG),
        ((1, 1, 0), ACROSS, ACROSS),
        ((0, 0, 1), ALONG, ALONG),
    ],
)
def test_facing_after_points_the_long_side_the_way_it_moved_most(
    end: base.lib.room.Cube, facing: base.lib.room.Facing, expected: base.lib.room.Facing
) -> None:
    """Along whichever direction it moved more; a diagonal or a step straight up keeps the
    facing."""
    assert base.lib.room.facing_after((0, 0, 0), end, facing) is expected


def test_step_to_adds_the_direction() -> None:
    assert base.lib.room.step_to((2, 3, 1), (-1, 1, 0)) == (1, 4, 1)


@dataclasses.dataclass(frozen=True)
class FloorHeightEntry:
    """One entry of a room data file's floor_heights, as its class gives it."""

    square: tuple[int, ...]
    height: int
    hidden: bool


@dataclasses.dataclass(frozen=True)
class RoomFileValues:
    """What the class built from a room data file holds, lists as tuples."""

    name: str
    size: tuple[int, ...]
    walls: tuple[tuple[int, ...], ...]
    difficult_terrain: tuple[tuple[int, ...], ...]
    floor_heights: tuple[FloorHeightEntry, ...]


def test_layout_from_turns_a_room_files_values_into_the_layout() -> None:
    values = RoomFileValues(
        "cellar",
        (6, 5, 3),
        ((1, 1, 0),),
        ((2, 2),),
        (FloorHeightEntry((3, 3), -2, True), FloorHeightEntry((4, 4), 1, False)),
    )
    assert base.lib.room.layout_from(values) == base.lib.room.RoomLayout(
        "cellar",
        (6, 5, 3),
        frozenset({(1, 1, 0)}),
        frozenset({(2, 2)}),
        frozendict({(3, 3): -2, (4, 4): 1}),
        frozenset({(3, 3)}),
    )


def place(
    room: base.lib.room.Room,
    name: str,
    corner: base.lib.room.Cube,
    side: str = "party",
    speeds: dict[str, int] | None = None,
) -> base.lib.unit.Unit:
    """A Medium unit called name, on side, standing in room at corner.

    Arguments:
        room: where it stands. Its board's core makes the unit's board.
        name: its name.
        corner: where it stands.
        side: which side it's on.
        speeds: its speeds, if not a 30-foot walk.
    """
    unit = base.test.building.new_unit(room.board.core, name, (), side=side, speeds=speeds)
    room.place(unit, corner, ALONG)
    return unit


def empty_room() -> base.lib.room.Room:
    """new_room's flat, empty room, 10 by 10 cubes and 4 high, with a core of its own."""
    return base.test.building.new_room(base.test.building.new_core())


def test_place_puts_a_unit_in_both_maps() -> None:
    room = empty_room()
    unit = place(room, "fighter", (2, 2, 0))
    unit_id = unit.board.board_id
    assert room.placement_of(unit).occupies == {(2, 2, 0)}
    assert room.contents((2, 2, 0)).occupied_by == [unit_id]
    assert unit_id in room.contents((3, 3, 0)).threatened_by


def test_place_refuses_a_wall() -> None:
    room = base.test.building.new_room(
        base.test.building.new_core(), walls=frozenset({(2, 2, 0)})
    )
    with pytest.raises(ValueError, match="can't stand at"):
        place(room, "fighter", (2, 2, 0))


def test_contents_of_a_cube_nothing_is_at_is_empty() -> None:
    assert empty_room().contents((5, 5, 0)) == base.lib.room.CubeContents()


def test_box_for_and_facing_for_use_the_units_body_and_place() -> None:
    room = empty_room()
    unit = place(room, "fighter", (2, 2, 0))
    assert room.box_for(unit, (4, 4, 0), ALONG) == {(4, 4, 0)}
    assert room.facing_for(unit, (3, 2, 0)) is ACROSS


def test_move_unit_moves_it_in_both_maps() -> None:
    room = empty_room()
    unit = place(room, "fighter", (2, 2, 0))
    unit_id = unit.board.board_id
    room.move_unit(unit, (5, 5, 0), ALONG)
    assert room.placement_of(unit).corner == (5, 5, 0)
    assert room.contents((2, 2, 0)).occupied_by == []
    assert room.contents((5, 5, 0)).occupied_by == [unit_id]


def test_update_threatens_works_the_threatened_cubes_out_where_the_unit_is() -> None:
    """Threatened cubes stay where they were until worked out again, as at a move's end."""
    room = empty_room()
    unit = place(room, "fighter", (2, 2, 0))
    unit_id = unit.board.board_id
    room.move_unit(unit, (6, 6, 0), ALONG)
    assert unit_id in room.contents((3, 3, 0)).threatened_by
    room.update_threatens(unit)
    assert unit_id not in room.contents((3, 3, 0)).threatened_by
    assert unit_id in room.contents((7, 7, 1)).threatened_by
    assert room.placement_of(unit).threatens == room.cubes_within(frozenset({(6, 6, 0)}), 5)


def test_cubes_within_leaves_out_the_box_walls_and_outside_the_room() -> None:
    room = base.test.building.new_room(
        base.test.building.new_core(), (3, 3, 1), walls=frozenset({(1, 0, 0)})
    )
    assert room.cubes_within(frozenset({(0, 0, 0)}), 5) == {(0, 1, 0), (1, 1, 0)}


@pytest.mark.parametrize(
    ("cube", "expected"),
    [
        ((0, 0, 0), True),
        ((9, 9, 3), True),
        ((10, 0, 0), False),
        ((0, 0, 4), False),
        ((1, 1, 0), False),
        ((2, 2, -2), True),
        ((2, 2, -3), False),
        ((3, 3, 0), False),
        ((3, 3, 1), True),
    ],
)
def test_is_open_means_inside_above_the_floor_and_not_a_wall(
    cube: base.lib.room.Cube, expected: bool
) -> None:
    """(1, 1, 0) is a wall, (2, 2) a pit 2 cubes deep and (3, 3) a ledge 1 cube up."""
    room = base.test.building.new_room(
        base.test.building.new_core(),
        walls=frozenset({(1, 1, 0)}),
        floor_heights={(2, 2): -2, (3, 3): 1},
    )
    assert room.is_open(cube) is expected


def test_distance_and_box_distance_measure_between_units_boxes() -> None:
    room = empty_room()
    fighter = place(room, "fighter", (0, 0, 0))
    goblin = place(room, "goblin", (3, 1, 0), "monsters")
    assert room.distance(fighter, goblin) == 15
    assert room.box_distance(frozenset({(0, 0, 0)}), frozenset({(0, 0, 3)})) == 15


def test_can_enter_checks_every_cube_and_who_is_there() -> None:
    """The fighter can pass through its ally the cleric but not stop there, can't enter the
    goblin's cube or a wall, and can stop where it is."""
    room = base.test.building.new_room(
        base.test.building.new_core(), walls=frozenset({(5, 5, 0)})
    )
    fighter = place(room, "fighter", (0, 0, 0))
    place(room, "cleric", (1, 0, 0))
    place(room, "goblin", (2, 0, 0), "monsters")
    assert room.can_enter(fighter, frozenset({(1, 0, 0)}), False)
    assert not room.can_enter(fighter, frozenset({(1, 0, 0)}), True)
    assert not room.can_enter(fighter, frozenset({(2, 0, 0)}), False)
    assert not room.can_enter(fighter, frozenset({(5, 5, 0)}), False)
    assert room.can_enter(fighter, frozenset({(0, 0, 0)}), True)


def test_floor_heights_as_the_room_has_them_and_as_a_unit_knows_them() -> None:
    """A hidden pit reads as floor at 0 to a unit until it learns of it."""
    room = base.test.building.new_room(
        base.test.building.new_core(),
        floor_heights={(2, 2): -2, (3, 3): 1},
        hidden=frozenset({(2, 2)}),
    )
    fighter = place(room, "fighter", (0, 0, 0))
    assert [room.floor_height(square) for square in ((0, 0), (2, 2), (3, 3))] == [0, -2, 1]
    assert room.known_floor_height(fighter, (2, 2)) == 0
    assert room.known_floor_height(fighter, (3, 3)) == 1
    room.learn(fighter, [(2, 2), (0, 0)])
    assert room.known_floor_height(fighter, (2, 2)) == -2
    assert room.known[fighter.board.board_id] == {(2, 2)}


def test_floor_under_is_the_highest_floor_under_the_box() -> None:
    core = base.test.building.new_core()
    room = base.test.building.new_room(core, floor_heights={(3, 2): 1, (2, 3): -1})
    ogre = base.test.building.new_unit(core, "ogre", (), body=base.lib.room.Body(2, 2, 2))
    assert room.floor_under(ogre, (2, 2, 1), ALONG) == 1


@pytest.mark.parametrize(
    ("speeds", "end", "expected"),
    [
        ({"walking": 30}, (2, 1, 0), 5),
        ({"walking": 30}, (2, 0, 0), 10),
        ({"walking": 30}, (1, 2, 1), 5),
        ({"walking": 30}, (2, 2, 1), 10),
        ({"walking": 30}, (0, 1, 2), 15),
        ({"walking": 30}, (0, 0, 2), 20),
        ({"walking": 30, "climbing": 30}, (0, 1, 2), 5),
        ({"walking": 30, "flying": 30}, (0, 1, 2), 5),
        ({"walking": 30, "flying": 30}, (2, 0, 0), 5),
    ],
)
def test_step_cost_on_the_ground_adds_difficult_terrain_and_climbing(
    speeds: dict[str, int], end: base.lib.room.Cube, expected: int
) -> None:
    """From (1, 1): (2, 0) and (2, 2) are difficult terrain, (1, 2) and (2, 2) a cube up (stairs,
    at no extra cost), and (0, 1) and (0, 0) two cubes up, a climb at 5 more a cube without a
    climbing speed. A unit that can fly flies where that's cheaper."""
    room = base.test.building.new_room(
        base.test.building.new_core(),
        difficult_terrain=frozenset({(2, 0), (2, 2), (0, 0)}),
        floor_heights={(1, 2): 1, (2, 2): 1, (0, 1): 2, (0, 0): 2},
    )
    unit = place(room, "unit", (1, 1, 0), speeds=speeds)
    assert room.step_cost(unit, ((1, 1, 0), ALONG), (end, ALONG), 0) == expected


@pytest.mark.parametrize(
    ("speeds", "start", "moved", "expected"),
    [
        ({"walking": 10, "flying": 60}, (1, 1, 0), 5, 5),
        ({"walking": 10, "flying": 60}, (1, 1, 0), 10, 5),
        ({"walking": 10}, (1, 1, 0), 10, None),
        ({"walking": 30, "flying": 10}, (1, 1, 1), 5, 5),
        ({"walking": 30, "flying": 10}, (1, 1, 1), 10, None),
    ],
)
def test_step_cost_allows_each_speed_only_up_to_its_own_feet(
    speeds: dict[str, int], start: base.lib.room.Cube, moved: int, expected: int | None
) -> None:
    """A step along the ground walks while the walking speed allows, then flies; a step in the
    air can only fly; and with no speed left, there's no step."""
    room = base.test.building.new_room(base.test.building.new_core())
    unit = place(room, "unit", start, speeds=speeds)
    end = (start[0] + 1, start[1], start[2])
    assert room.step_cost(unit, (start, ALONG), (end, ALONG), moved) == expected


def test_next_places_for_a_walker_stay_on_the_floor_and_off_known_drops() -> None:
    """A walker at (1, 1) goes to the 8 squares around it, standing on each one's floor: up onto
    the ledge at (2, 2), onto the hidden pit at (0, 0) as if it were flat, but not into the known
    pit at (2, 0), and not into the wall at (0, 2)."""
    room = base.test.building.new_room(
        base.test.building.new_core(),
        walls=frozenset({(0, 2, 0)}),
        floor_heights={(2, 2): 1, (0, 0): -2, (2, 0): -2},
        hidden=frozenset({(0, 0)}),
    )
    walker = place(room, "walker", (1, 1, 0))
    search = base.lib.room.PathSearch(room, walker, False)
    corners = {corner for corner, _ in search.next_places(((1, 1, 0), ALONG))}
    assert corners == {(0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 1, 0), (1, 2, 0), (2, 2, 1)}


def test_next_places_for_a_flier_go_any_way_the_room_is_open() -> None:
    room = empty_room()
    flier = place(room, "flier", (5, 5, 1), speeds={"flying": 30})
    search = base.lib.room.PathSearch(room, flier, False)
    assert len(search.next_places(((5, 5, 1), ALONG))) == 26


def test_next_places_keep_out_of_an_enemys_cube() -> None:
    room = empty_room()
    walker = place(room, "walker", (1, 1, 0))
    place(room, "goblin", (2, 1, 0), "monsters")
    search = base.lib.room.PathSearch(room, walker, False)
    corners = {corner for corner, _ in search.next_places(((1, 1, 0), ALONG))}
    assert (2, 1, 0) not in corners


def give_reaction(unit: base.lib.unit.Unit) -> None:
    """Give unit a reaction with one option, so it counts as having its reaction."""
    option = base.test.stand_ins.RaisesArmorClassAsReaction()
    unit.add_subscription(base.lib.effects.Reaction(unit, [option]))


def test_path_search_provokes_when_leaving_the_reach_of_an_enemy_with_its_reaction() -> None:
    """The goblin at (3, 0) threatens (2, 0) and (2, 1); stepping from (2, 0) to (1, 0) leaves
    its reach, and to (2, 1) doesn't."""
    room = empty_room()
    fighter = place(room, "fighter", (2, 0, 0))
    goblin = place(room, "goblin", (3, 0, 0), "monsters")
    give_reaction(goblin)
    search = base.lib.room.PathSearch(room, fighter, True)
    start = frozenset({(2, 0, 0)})
    assert search.provokes(start, frozenset({(1, 0, 0)}))
    assert not search.provokes(start, frozenset({(2, 1, 0)}))


def test_path_search_provokes_not_from_an_ally_or_an_enemy_without_a_reaction() -> None:
    room = empty_room()
    fighter = place(room, "fighter", (2, 0, 0))
    place(room, "cleric", (3, 0, 0))
    place(room, "goblin", (2, 1, 0), "monsters")
    search = base.lib.room.PathSearch(room, fighter, True)
    assert not search.provokes(frozenset({(2, 0, 0)}), frozenset({(0, 0, 0)}))


def test_is_leaving_reach_means_from_a_cube_the_watcher_threatens_to_none() -> None:
    room = empty_room()
    fighter = place(room, "fighter", (2, 0, 0))
    goblin = place(room, "goblin", (3, 0, 0), "monsters")
    assert room.is_leaving_reach(fighter, goblin, (1, 0, 0))
    assert not room.is_leaving_reach(fighter, goblin, (2, 1, 0))


def test_path_goes_around_a_wall() -> None:
    """A wall across (2, 0) and (2, 1) sends the walker up to row 2 and back."""
    room = base.test.building.new_room(
        base.test.building.new_core(), walls=frozenset({(2, 0, 0), (2, 1, 0)})
    )
    walker = place(room, "walker", (1, 0, 0))
    path = room.path(walker, lambda box: (3, 0, 0) in box, False)
    assert len(path) == 4
    assert path[-1] == (3, 0, 0)
    assert (2, 2, 0) in path


def test_path_is_empty_when_already_there_or_no_way_there() -> None:
    room = base.test.building.new_room(
        base.test.building.new_core(),
        (3, 1, 1),
        walls=frozenset({(1, 0, 0)}),
    )
    walker = place(room, "walker", (0, 0, 0))
    assert not room.path(walker, lambda box: (0, 0, 0) in box, False)
    assert not room.path(walker, lambda box: (2, 0, 0) in box, False)


@pytest.mark.parametrize(
    ("speeds", "expected"),
    [({"walking": 10}, 4), ({"walking": 10, "climbing": 30}, 0)],
)
def test_path_keeps_each_speed_to_its_own_feet_a_turn(
    speeds: dict[str, int], expected: int
) -> None:
    """20 feet of floor: a unit that only walks 10 feet a turn gets there over two turns, but one
    that can move 30 with only 10 of it walking can't walk the rest, so no path is found."""
    room = base.test.building.new_room(base.test.building.new_core())
    walker = place(room, "walker", (0, 0, 0), speeds=speeds)
    assert len(room.path(walker, lambda box: (4, 0, 0) in box, False)) == expected


def is_at_far_corner(box: frozenset[base.lib.room.Cube]) -> bool:
    """True if box is at (4, 4), a path search's goal."""
    return (4, 4, 0) in box


def provoked_steps(
    room: base.lib.room.Room, unit: base.lib.unit.Unit, path: list[base.lib.room.Cube]
) -> int:
    """How many steps of path, from where unit is, leave an enemy's reach."""
    search = base.lib.room.PathSearch(room, unit, True)
    boxes = [frozenset({corner}) for corner in [room.placement_of(unit).corner, *path]]
    return sum(search.provokes(*step) for step in zip(boxes, boxes[1:]))


def test_path_goes_around_a_reach_it_would_leave_unless_it_risks_it() -> None:
    """The goblin at (2, 2) threatens the 3 by 3 around it. From (0, 0) to (4, 4), the shortest
    ways pass through its reach and leave it; a careful path goes around, taking longer."""
    room = empty_room()
    walker = place(room, "walker", (0, 0, 0))
    goblin = place(room, "goblin", (2, 2, 0), "monsters")
    give_reaction(goblin)
    risky = room.path(walker, is_at_far_corner, False)
    careful = room.path(walker, is_at_far_corner, True)
    assert len(risky) == 5
    assert provoked_steps(room, walker, risky) == 1
    assert provoked_steps(room, walker, careful) == 0
    assert len(careful) > len(risky)


def test_fall_if_unsupported_drops_a_walker_into_a_hidden_pit() -> None:
    """A walker over a hidden pit 2 cubes deep falls 10 feet: it learns of the pit, the fall and
    its landing are published, and it takes 1d6 bludgeoning (a 4)."""
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    room = base.test.building.new_room(
        core, floor_heights={(2, 2): -2}, hidden=frozenset({(2, 2)})
    )
    walker = base.test.building.new_unit(core, "walker", (4,))
    room.place(walker, (2, 2, 0), ALONG)
    assert room.fall_if_unsupported(walker)
    assert room.placement_of(walker).corner == (2, 2, -2)
    assert room.known[walker.board.board_id] == {(2, 2)}
    assert walker.hit_points.current == 16
    assert base.test.building.published(log)[:2] == [
        ("Fall", room.board.board_id),
        ("Move", room.board.board_id),
    ]


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class SlowsFalls(base.lib.events.Subscription[base.lib.unit.Unit]):
    """Lowers its owner's falling damage by 5, as Slow Fall does, and no other damage."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> bool:
        """Lower the damage if a fall caused it, and go on listening."""
        if isinstance(event.cause, base.lib.event_kinds.Fall):
            event.whole_hit_changes.append(base.lib.damage.Add("Slow Fall", -5))
        return True


def test_fall_if_unsupported_deals_damage_a_rule_on_falling_damage_can_lower() -> None:
    """The fall is the damage's cause, so a rule like Slow Fall finds it there: a 4 less 5."""
    core = base.test.building.new_core()
    room = base.test.building.new_room(core, floor_heights={(2, 2): -2})
    walker = base.test.building.new_unit(core, "walker", (4,))
    room.place(walker, (2, 2, 0), ALONG)
    walker.add_subscription(SlowsFalls(walker))
    assert room.fall_if_unsupported(walker)
    assert walker.hit_points.current == 20


def test_fall_if_unsupported_leaves_a_flier_or_a_unit_on_the_floor() -> None:
    room = base.test.building.new_room(base.test.building.new_core(), floor_heights={(2, 2): -2})
    flier = place(room, "flier", (2, 2, 0), speeds={"flying": 30})
    walker = place(room, "walker", (0, 0, 0))
    assert not room.fall_if_unsupported(flier)
    assert not room.fall_if_unsupported(walker)


def test_tracks_threats_works_threats_out_again_on_every_move() -> None:
    room = empty_room()
    unit = place(room, "fighter", (2, 2, 0))
    room.move_unit(unit, (6, 6, 0), ALONG)
    room.board.publish(base.lib.event_kinds.Move(unit, ((6, 6, 0),), False))
    assert unit.board.board_id not in room.contents((3, 3, 0)).threatened_by
