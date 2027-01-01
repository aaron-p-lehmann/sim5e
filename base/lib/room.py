"""Rooms: the place a fight happens, in 5-foot cubes, and where everything in it is
(base/docs/design/rooms_motion_and_controllers.md). The Room publishes what the environment does,
such as a unit falling, keeps where every unit is in its two maps, and answers the plain
questions: how far apart two units are, whether a unit can enter a cube, what a step costs, and
the cheapest path for a unit to somewhere it wants to be."""

import collections.abc
import dataclasses
import enum
import heapq
import itertools
import typing

import base.lib.damage
import base.lib.effects
import base.lib.event_kinds
import base.lib.events

# unit.py imports this module to move units, so importing unit here at run time would be a cycle.
# The room only names units in type hints, so mypy alone needs the import.
if typing.TYPE_CHECKING:
    import base.lib.unit

# A cube: how many cubes across, along and up from the room's corner
type Cube = tuple[int, int, int]
# A square of the floor: how many cubes across and along from the room's corner
type Square = tuple[int, int]

FEET_PER_CUBE = 5

# The extra cost the path search puts on a step that would draw an opportunity attack, so it takes
# such a step only when there's no other way in. Larger than any path through a room could cost.
PROVOKING_COST = 1000

# The cubes a step can go to: one cube in any direction. A walker uses only those on the level,
# and the floor decides how high it stands.
DIRECTIONS: tuple[Cube, ...] = tuple(
    (across, along, up)
    for across in (-1, 0, 1)
    for along in (-1, 0, 1)
    for up in (-1, 0, 1)
    if (across, along, up) != (0, 0, 0)
)
LEVEL_DIRECTIONS = tuple(direction for direction in DIRECTIONS if direction[2] == 0)


class Facing(enum.Enum):
    """Which way a box's long side points, for a box whose footprint isn't square: across (along
    the first of a cube's numbers) or along (the second). A square footprint points either way."""

    ACROSS = enum.auto()
    ALONG = enum.auto()


@dataclasses.dataclass(frozen=True, slots=True)
class Body:
    """The box of cubes a unit takes up: the space opponents can't walk through, not the shape of
    the creature.

    Fields:
        width: how many cubes across its short side is.
        length: how many cubes across its long side is; the same as width for a square footprint.
        height: how many cubes tall it is.
    """

    width: int
    length: int
    height: int


def box_at(corner: Cube, body: Body, facing: Facing) -> frozenset[Cube]:
    """The cubes a body takes up with its corner nearest the room's corner at corner.

    Arguments:
        corner: the body's lowest cube nearest the room's corner.
        body: how big the box is.
        facing: which way its long side points.
    """
    if facing is Facing.ACROSS:
        cubes_across, cubes_along = body.length, body.width
    else:
        cubes_across, cubes_along = body.width, body.length
    return frozenset(
        (corner[0] + across, corner[1] + along, corner[2] + up)
        for across in range(cubes_across)
        for along in range(cubes_along)
        for up in range(body.height)
    )


def distance_between(first: frozenset[Cube], second: frozenset[Cube]) -> int:
    """The distance in feet between the nearest cubes of two boxes: the largest of the three
    counts of cubes between them (across, along and up), each cube 5 feet, diagonals included. 0
    when the boxes overlap; 5 when they're next to each other."""
    counts = [
        max(
            0,
            min(cube[axis] for cube in first) - max(cube[axis] for cube in second),
            min(cube[axis] for cube in second) - max(cube[axis] for cube in first),
        )
        for axis in range(3)
    ]
    return max(counts) * FEET_PER_CUBE


def step_to(corner: Cube, direction: Cube) -> Cube:
    """The cube one step from corner in direction."""
    return (corner[0] + direction[0], corner[1] + direction[1], corner[2] + direction[2])


def facing_after(start: Cube, end: Cube, facing: Facing) -> Facing:
    """The way a unit's long side points after a step from start to end: along whichever of
    across or along it moved more, or as it was after a diagonal or straight up or down."""
    across = abs(end[0] - start[0])
    along = abs(end[1] - start[1])
    if across > along:
        result = Facing.ACROSS
    elif along > across:
        result = Facing.ALONG
    else:
        result = facing
    return result


@dataclasses.dataclass(frozen=True, slots=True)
class RoomLayout:
    """What a room's data file gives: its size and what's in it, fixed for the fight.

    Fields:
        name: the room's name, which names its board.
        size: how many cubes across, along and up the room is.
        walls: the cubes nobody can enter.
        difficult_terrain: the squares that cost an extra 5 feet to enter.
        floor_heights: the squares whose floor isn't at 0, each with its height in cubes. A pit
            is floor below 0.
        hidden: the squares in floor_heights that a unit doesn't know about until it learns of
            them, such as a hidden pit.
    """

    name: str
    size: Cube
    walls: frozenset[Cube]
    difficult_terrain: frozenset[Square]
    floor_heights: frozendict[Square, int]
    hidden: frozenset[Square]


class FloorHeightData(typing.Protocol):
    """One entry in a room data file's floor_heights."""

    @property
    def square(self) -> collections.abc.Sequence[int]:
        """The square, across and along."""

    @property
    def height(self) -> int:
        """Its floor's height, in cubes."""

    @property
    def hidden(self) -> bool:
        """Whether units don't know about it until they learn of it."""


class RoomData(typing.Protocol):
    """What the class generated from a room data file holds (base/datafiles/mixins/room.json)."""

    @property
    def name(self) -> str:
        """The room's name."""

    @property
    def size(self) -> collections.abc.Sequence[int]:
        """Across, along and up, in cubes."""

    @property
    def walls(self) -> collections.abc.Sequence[collections.abc.Sequence[int]]:
        """The cubes nobody can enter."""

    @property
    def difficult_terrain(self) -> collections.abc.Sequence[collections.abc.Sequence[int]]:
        """The squares that cost an extra 5 feet to enter."""

    @property
    def floor_heights(self) -> collections.abc.Sequence[FloorHeightData]:
        """The squares whose floor isn't at 0."""


def layout_from(data: RoomData) -> RoomLayout:
    """The layout a room's data file gives, with its coordinates as the tuples the Room uses."""
    return RoomLayout(
        data.name,
        (data.size[0], data.size[1], data.size[2]),
        frozenset((wall[0], wall[1], wall[2]) for wall in data.walls),
        frozenset((square[0], square[1]) for square in data.difficult_terrain),
        frozendict(
            {(entry.square[0], entry.square[1]): entry.height for entry in data.floor_heights}
        ),
        frozenset(
            (entry.square[0], entry.square[1]) for entry in data.floor_heights if entry.hidden
        ),
    )


@dataclasses.dataclass(slots=True)
class Placement:
    """Where one unit is: the Room's map by object.

    Fields:
        corner: its box's lowest cube nearest the room's corner.
        facing: which way its box's long side points.
        occupies: the cubes its box takes up.
        threatens: the cubes within its reach, outside its box, worked out where its last move
            ended.
    """

    corner: Cube
    facing: Facing
    occupies: frozenset[Cube]
    threatens: frozenset[Cube]


@dataclasses.dataclass(slots=True)
class CubeContents:
    """What's at one cube: the Room's map by cube.

    Fields:
        occupied_by: the ids of the units whose boxes take it up.
        threatened_by: the ids of the units whose reach covers it.
    """

    occupied_by: list[str] = dataclasses.field(default_factory=list)
    threatened_by: set[str] = dataclasses.field(default_factory=set)


@dataclasses.dataclass(slots=True, eq=False)
class Room(base.lib.events.Subscriber):
    """A room: its layout, its board, and where every unit in it is, kept in two maps, by object
    (placements) and by cube (cubes), so both questions are one lookup. Every change to where a
    unit is goes through move_unit, and every change to what it threatens through
    update_threatens, each changing both maps, so the two never disagree. Units are named by
    their boards' ids, as the event log names them.

    Fields:
        core: only for making its board.
        layout: what the room's data file gives.
        board: where movement and what the environment does are published.
        units: the units in the room, by id.
        placements: the map by object.
        cubes: the map by cube, holding only cubes something occupies or threatens.
        known: for each unit's id, the hidden squares it has learned of.
    """

    core: dataclasses.InitVar[base.lib.events.EventCore]
    layout: RoomLayout
    board: base.lib.events.Board = dataclasses.field(init=False)
    units: dict[str, base.lib.unit.Unit] = dataclasses.field(default_factory=dict, init=False)
    placements: dict[str, Placement] = dataclasses.field(default_factory=dict, init=False)
    cubes: dict[Cube, CubeContents] = dataclasses.field(default_factory=dict, init=False)
    known: dict[str, set[Square]] = dataclasses.field(default_factory=dict, init=False)

    def __post_init__(self, core: base.lib.events.EventCore) -> None:
        self.board = core.new_board("room", self.layout.name)
        self.add_subscription(TracksThreats(self))

    def place(self, unit: base.lib.unit.Unit, corner: Cube, facing: Facing) -> None:
        """Put unit in the room, as a fight does where a unit starts. Raises ValueError if it
        can't stand there."""
        if not self.can_enter(unit, box_at(corner, unit.stats.room.body, facing), True):
            raise ValueError(f"{unit.stats.name} can't stand at {corner}")
        unit_id = unit.board.board_id
        self.units[unit_id] = unit
        self.known[unit_id] = set()
        self.placements[unit_id] = Placement(corner, facing, frozenset(), frozenset())
        self.move_unit(unit, corner, facing)
        self.update_threatens(unit)

    def box_for(self, unit: base.lib.unit.Unit, corner: Cube, facing: Facing) -> frozenset[Cube]:
        """The cubes unit's box would take up at corner, pointing facing."""
        return box_at(corner, unit.stats.room.body, facing)

    def facing_for(self, unit: base.lib.unit.Unit, end: Cube) -> Facing:
        """The way unit's long side would point after a step from where it is to end."""
        placement = self.placement_of(unit)
        return facing_after(placement.corner, end, placement.facing)

    def placement_of(self, unit: base.lib.unit.Unit) -> Placement:
        """Where unit is."""
        return self.placements[unit.board.board_id]

    def contents(self, cube: Cube) -> CubeContents:
        """What's at cube; nothing, for a cube the map doesn't hold."""
        try:
            found = self.cubes[cube]
        except KeyError:
            found = CubeContents()
        return found

    def move_unit(self, unit: base.lib.unit.Unit, corner: Cube, facing: Facing) -> None:
        """Move unit's box to corner, pointing its long side facing, in both maps. The only way
        anything moves."""
        unit_id = unit.board.board_id
        placement = self.placements[unit_id]
        for cube in placement.occupies:
            self.cubes[cube].occupied_by.remove(unit_id)
        placement.corner = corner
        placement.facing = facing
        placement.occupies = box_at(corner, unit.stats.room.body, facing)
        for cube in placement.occupies:
            self.cubes.setdefault(cube, CubeContents()).occupied_by.append(unit_id)

    def update_threatens(self, unit: base.lib.unit.Unit) -> None:
        """Work out again, in both maps, the cubes unit threatens: those within its reach of its
        box, outside the box and the walls."""
        unit_id = unit.board.board_id
        placement = self.placements[unit_id]
        for cube in placement.threatens:
            self.cubes[cube].threatened_by.discard(unit_id)
        placement.threatens = self.cubes_within(
            placement.occupies, unit.stats.room.reach_feet
        )
        for cube in placement.threatens:
            self.cubes.setdefault(cube, CubeContents()).threatened_by.add(unit_id)

    def cubes_within(self, box: frozenset[Cube], feet: int) -> frozenset[Cube]:
        """The cubes in the room, outside box and the walls, within feet of it."""
        reach = feet // FEET_PER_CUBE
        spans = [
            range(
                min(cube[axis] for cube in box) - reach,
                max(cube[axis] for cube in box) + reach + 1,
            )
            for axis in range(3)
        ]
        return frozenset(
            (across, along, up)
            for across in spans[0]
            for along in spans[1]
            for up in spans[2]
            if (across, along, up) not in box and self.is_open((across, along, up))
        )

    def is_open(self, cube: Cube) -> bool:
        """True if cube is inside the room, at or above its square's floor (so a pit's cubes are
        open, and the ground under a ledge isn't), and isn't a wall."""
        inside = 0 <= cube[0] < self.layout.size[0] and 0 <= cube[1] < self.layout.size[1]
        above_floor = inside and self.floor_height((cube[0], cube[1])) <= cube[2]
        return above_floor and cube[2] < self.layout.size[2] and cube not in self.layout.walls

    def distance(self, first: base.lib.unit.Unit, second: base.lib.unit.Unit) -> int:
        """How far apart two units are, in feet, between the nearest cubes of their boxes."""
        return distance_between(
            self.placement_of(first).occupies, self.placement_of(second).occupies
        )

    def box_distance(self, first: frozenset[Cube], second: frozenset[Cube]) -> int:
        """How far apart two boxes are, in feet, for code that asks about a box a unit isn't in
        yet, such as a path search's goal."""
        return distance_between(first, second)

    def can_enter(
        self, unit: base.lib.unit.Unit, box: frozenset[Cube], is_stopping: bool
    ) -> bool:
        """True if unit's box can be at box: every cube open, and everyone else there someone it
        can share a cube with.

        Arguments:
            unit: who is moving.
            box: the cubes it would take up.
            is_stopping: whether it would end its move there.
        """
        unit_id = unit.board.board_id
        return all(self.is_open(cube) for cube in box) and all(
            unit.can_share_with(self.units[other_id], is_stopping)
            for cube in box
            for other_id in self.contents(cube).occupied_by
            if other_id != unit_id
        )

    def floor_height(self, square: Square) -> int:
        """The height of square's floor, in cubes."""
        return self.layout.floor_heights.get(square, 0)

    def known_floor_height(self, unit: base.lib.unit.Unit, square: Square) -> int:
        """The height of square's floor as unit knows it: 0 for a hidden square it hasn't learned
        of."""
        is_unknown = (
            square in self.layout.hidden and square not in self.known[unit.board.board_id]
        )
        return 0 if is_unknown else self.floor_height(square)

    def floor_under(self, unit: base.lib.unit.Unit, corner: Cube, facing: Facing) -> int:
        """The highest floor under unit's box at corner, which is what it would stand on."""
        box = box_at(corner, unit.stats.room.body, facing)
        return max(self.floor_height((cube[0], cube[1])) for cube in box)

    def step_cost(
        self, unit: base.lib.unit.Unit, start: Place, end: Place, moved: int
    ) -> int | None:
        """What a step from start to end costs unit, in feet, by the cheapest of its speeds that
        allows it; None if none does. A speed allows a step if the feet moved so far and the
        step's cost come to no more than that speed (PHB p.190, switching between speeds).

        A step that starts or ends with nothing under the unit, as far as it knows, is flying, at
        5 feet; so a walker steps onto a hidden pit it doesn't know of, and falls. A step on the
        ground goes by whichever allowed speed costs least, walking first when they cost the same,
        so a unit that can fly still walks while its walking speed allows. Walking costs 5 feet,
        5 more into difficult terrain; a step up one cube is stairs or a slope, at no extra cost.
        A step up two or more is a climb: by the climbing speed, at 5 feet, if the unit has one,
        and otherwise by walking, at 5 more for each cube climbed (PHB p.182).

        Arguments:
            unit: who steps.
            start: where its box is, corner and facing.
            end: where its box would be after the step.
            moved: how many feet it has moved this turn before the step.
        """
        rise = end[0][2] - start[0][2]
        is_on_ground = all(
            corner[2]
            == max(
                self.known_floor_height(unit, (cube[0], cube[1]))
                for cube in box_at(corner, unit.stats.room.body, facing)
            )
            for corner, facing in (start, end)
        )
        walking = FEET_PER_CUBE
        if (end[0][0], end[0][1]) in self.layout.difficult_terrain:
            walking += FEET_PER_CUBE
        if rise > 1:
            walking += rise * FEET_PER_CUBE
        choices: list[tuple[str, int]] = [("flying", FEET_PER_CUBE)]
        if is_on_ground and rise > 1:
            choices = [("climbing", FEET_PER_CUBE), ("walking", walking), *choices]
        elif is_on_ground:
            choices = [("walking", walking), *choices]
        speeds = unit.stats.room.speeds
        allowed = [cost for speed, cost in choices if moved + cost <= speeds.get(speed, 0)]
        return min(allowed) if allowed else None

    def is_leaving_reach(
        self, mover: base.lib.unit.Unit, watcher: base.lib.unit.Unit, end: Cube
    ) -> bool:
        """True if mover's step to end takes it from a cube watcher threatens to none it does."""
        placement = self.placement_of(mover)
        end_facing = facing_after(placement.corner, end, placement.facing)
        end_box = box_at(end, mover.stats.room.body, end_facing)
        watcher_id = watcher.board.board_id
        return any(
            watcher_id in self.contents(cube).threatened_by for cube in placement.occupies
        ) and not any(watcher_id in self.contents(cube).threatened_by for cube in end_box)

    def path(
        self,
        unit: base.lib.unit.Unit,
        is_goal: collections.abc.Callable[[frozenset[Cube]], bool],
        avoids_provoking: bool,
    ) -> list[Cube]:
        """The cheapest path for unit, as it knows the room, to a place where it can end its move
        and is_goal is true of its box there: the corners it steps to, in order, not counting
        where it is. Empty if it's there already, or can't get there. See PathSearch.

        Arguments:
            unit: who moves.
            is_goal: whether a box is somewhere unit wants to end up, such as within reach of its
                target.
            avoids_provoking: whether a step that leaves an enemy's reach costs PROVOKING_COST
                more, so the path takes one only when there's no other way.
        """
        return PathSearch(self, unit, avoids_provoking).search(is_goal)

    def learn(self, unit: base.lib.unit.Unit, squares: collections.abc.Iterable[Square]) -> None:
        """unit learns of the hidden squares among squares, as when it falls into one."""
        self.known[unit.board.board_id].update(
            square for square in squares if square in self.layout.hidden
        )

    def fall_if_unsupported(self, unit: base.lib.unit.Unit) -> bool:
        """Drop unit to the floor if it isn't a flier and nothing is under it, as when it walks
        over a hidden pit: it learns of the squares under it, the fall is published, it lands, and
        it takes the book's falling damage, 1d6 bludgeoning for each 10 feet, at most 20d6, with
        the fall as its cause, so rules like Slow Fall can lower it. Returns whether it fell."""
        placement = self.placement_of(unit)
        floor = self.floor_under(unit, placement.corner, placement.facing)
        falls = not unit.is_flier() and placement.corner[2] > floor
        if falls:
            self.learn(unit, {(cube[0], cube[1]) for cube in placement.occupies})
            fall = base.lib.event_kinds.Fall(unit, (placement.corner[2] - floor) * FEET_PER_CUBE)
            self.board.publish(fall)
            landing = (placement.corner[0], placement.corner[1], floor)
            self.move_unit(unit, landing, placement.facing)
            self.board.publish(base.lib.event_kinds.Move(unit, (landing,), False))
            dice = min(20, fall.feet // 10)
            if dice > 0:
                bludgeoning = base.lib.damage.DamagePart("bludgeoning", dice, 6, 0)
                unit.deal_damage(unit, fall, [bludgeoning], False)
        return falls


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class TracksThreats(base.lib.events.Subscription[Room]):
    """Works out again the cubes a unit threatens whenever a move of its ends, forced moves
    included, by listening for Move on the room's own board."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.Move, self.move)

    def move(self, event: base.lib.event_kinds.Move) -> bool:
        """Work out the mover's threatened cubes where it is now, and go on listening."""
        self.owner.update_threatens(event.mover)
        return True


# A place a unit's box can be: its corner, and the way its long side points
type Place = tuple[Cube, Facing]


@dataclasses.dataclass(frozen=True, slots=True)
class PathSearch:
    """The search for the cheapest path for one unit through a room, as the unit knows it: a
    walker keeps to the floor and out of pits it knows of, a flier goes any way, and a step that
    leaves an enemy's reach costs PROVOKING_COST more when the unit avoids provoking.

    Fields:
        room: where the unit moves.
        unit: who moves.
        avoids_provoking: whether steps that draw opportunity attacks cost more.
    """

    room: Room
    unit: base.lib.unit.Unit
    avoids_provoking: bool

    def search(self, is_goal: collections.abc.Callable[[frozenset[Cube]], bool]) -> list[Cube]:
        """The corners of the cheapest path to a place where the unit can end its move and
        is_goal is true of its box, in order; empty if it's there already or can't get there.
        Cheapest first (Dijkstra's search), so the first goal reached is the cheapest."""
        placement = self.room.placement_of(self.unit)
        start = (placement.corner, placement.facing)
        costs = {start: 0}
        feet = {start: 0}
        came_from: dict[Place, Place] = {}
        order = itertools.count()
        waiting = [(0, next(order), start)]
        found: Place | None = None
        while waiting and found is None:
            cost, _, here = heapq.heappop(waiting)
            if self.is_end(here, is_goal):
                found = here
            elif cost == costs[here]:
                for there in self.next_places(here):
                    step = self.step_cost(here, there, feet[here])
                    if step is not None:
                        there_cost = cost + step[0]
                        if there_cost < costs.get(there, there_cost + 1):
                            costs[there] = there_cost
                            feet[there] = feet[here] + step[1]
                            came_from[there] = here
                            heapq.heappush(waiting, (there_cost, next(order), there))
        return corners_to(found, start, came_from)

    def box(self, place: Place) -> frozenset[Cube]:
        """The unit's box at place."""
        return box_at(place[0], self.unit.stats.room.body, place[1])

    def is_end(
        self, place: Place, is_goal: collections.abc.Callable[[frozenset[Cube]], bool]
    ) -> bool:
        """True if the unit can end its move at place, and is_goal is true of its box there."""
        box = self.box(place)
        return is_goal(box) and self.room.can_enter(self.unit, box, True)

    def step_cost(self, here: Place, there: Place, feet: int) -> tuple[int, int] | None:
        """What a step from here to there counts as in the search, and what it costs to move, in
        feet; None if none of the unit's speeds allows it. It counts PROVOKING_COST more if it
        would draw an opportunity attack the unit avoids.

        Arguments:
            here: where the step starts.
            there: where it ends.
            feet: the feet moved along the path so far. Those past what's left of this turn's
                movement are counted from the turn they'd be moved in, since each turn starts
                the count again.
        """
        moved = self.unit.speed() - self.unit.movement_left + feet
        if self.unit.speed() > 0:
            moved %= self.unit.speed()
        cost = self.room.step_cost(self.unit, here, there, moved)
        result: tuple[int, int] | None = None
        if cost is not None:
            counted = cost
            if self.avoids_provoking and self.provokes(self.box(here), self.box(there)):
                counted += PROVOKING_COST
            result = (counted, cost)
        return result

    def next_places(self, here: Place) -> list[Place]:
        """Where the unit's box could go in one step from here, as the unit knows the room: any
        direction for a flier; for a walker, a step on the level onto the floor there, climbing up
        or stepping down at most one cube, so it doesn't walk into a pit it knows of."""
        corner, facing = here
        steps: list[Place] = []
        if self.unit.is_flier():
            for direction in DIRECTIONS:
                end = step_to(corner, direction)
                steps.append((end, facing_after(corner, end, facing)))
        else:
            for direction in LEVEL_DIRECTIONS:
                level = step_to(corner, direction)
                new_facing = facing_after(corner, level, facing)
                floor = max(
                    self.room.known_floor_height(self.unit, (cube[0], cube[1]))
                    for cube in box_at(level, self.unit.stats.room.body, new_facing)
                )
                if floor >= corner[2] - 1:
                    steps.append(((level[0], level[1], floor), new_facing))
        return [step for step in steps if self.room.can_enter(self.unit, self.box(step), False)]

    def provokes(self, start: frozenset[Cube], end: frozenset[Cube]) -> bool:
        """True if a step from box start to box end leaves the reach of an enemy who still has
        its reaction."""
        threatening_start = {
            threatener for cube in start for threatener in self.room.contents(cube).threatened_by
        }
        threatening_end = {
            threatener for cube in end for threatener in self.room.contents(cube).threatened_by
        }
        return any(
            self.unit.is_enemy_of(self.room.units[threatener])
            and base.lib.effects.has_reaction(self.room.units[threatener])
            for threatener in threatening_start - threatening_end
        )


def corners_to(found: Place | None, start: Place, came_from: dict[Place, Place]) -> list[Cube]:
    """The corners of the path the search found to found, from start, following came_from back;
    empty if it found nothing, or found start itself."""
    corners: list[Cube] = []
    while found is not None and found != start:
        corners.insert(0, found[0])
        found = came_from[found]
    return corners
