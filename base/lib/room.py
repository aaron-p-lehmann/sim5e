"""Rooms: the place a fight happens, in 5-foot cubes, and where everything in it is
(base/docs/design/rooms_motion_and_controllers.md). The Room publishes what the environment does,
such as a unit falling, keeps where every unit is in its two maps, and answers the plain
questions: how far apart two units are, whether a unit can enter a cube, what a step costs, and
the cheapest path for a unit to somewhere it wants to be."""

import collections.abc
import dataclasses
import enum
import functools
import heapq
import itertools
import typing

import base.lib.damage
import base.lib.effects
import base.lib.event_kinds
import base.lib.events
import base.lib.movement

# unit.py imports this module to move units, so importing unit here at run time would be a cycle.
# The room only names units in type hints, so mypy alone needs the import.
if typing.TYPE_CHECKING:
    import base.lib.unit

# A cube: how many cubes across, along and up from the room's corner
type Cube = tuple[int, int, int]

FEET_PER_CUBE = 5

# The extra cost the path search puts on a step that would draw an opportunity attack, so it takes
# such a step only when there's no other way in. Larger than any path through a room could cost.
PROVOKING_COST = 1000

# The cubes a step can go to: one cube in any direction. A walker uses only those on the level,
# and what's under it, or in front of it, decides how high it stands.
DIRECTIONS: tuple[Cube, ...] = tuple(
    (across, along, up)
    for across in (-1, 0, 1)
    for along in (-1, 0, 1)
    for up in (-1, 0, 1)
    if (across, along, up) != (0, 0, 0)
)
LEVEL_DIRECTIONS = tuple(direction for direction in DIRECTIONS if direction[2] == 0)
# How many boxes box_at remembers: far more than a fight's rooms and bodies need at once.
BOXES_REMEMBERED = 65536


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


@functools.lru_cache(maxsize=BOXES_REMEMBERED)
def box_at(corner: Cube, body: Body, facing: Facing) -> frozenset[Cube]:
    """The cubes a body takes up with its corner nearest the room's corner at corner.

    Remembered, since a step asks for the same boxes several times and a search asks for each
    place's box again from every step into it; the answer is a frozenset, so sharing it is safe.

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


def cubes_in(
    corner: collections.abc.Sequence[int], size: collections.abc.Sequence[int]
) -> set[Cube]:
    """The cubes of a box given by its corner nearest the room's corner and its size in cubes."""
    return {
        (corner[0] + across, corner[1] + along, corner[2] + up)
        for across in range(size[0])
        for along in range(size[1])
        for up in range(size[2])
    }


def by_preference(
    steps: list[tuple[int, str]], preferences: collections.abc.Sequence[str]
) -> list[tuple[int, str]]:
    """steps, each a cost and a speed, in the order of preferences, first choice first; a speed
    preferences leaves out goes after those it names, keeping its place among its like."""
    rank = {speed: place for place, speed in enumerate(preferences)}
    return sorted(steps, key=lambda step: rank.get(step[1], len(rank)))


@dataclasses.dataclass(frozen=True, slots=True)
class RoomLayout:
    """What a room's data file gives: its size and what's in it, fixed for the fight. Every cube
    inside the room is solid or open; nothing goes past the room's edge, and its bottom counts as
    solid ground.

    Fields:
        name: the room's name, which names its board.
        size: how many cubes across, along and up the room is.
        solid: the cubes nobody can be in: walls, the ground, floors, ledges and stairs. A unit
            stands on the nearest one below it.
        climbable: the solid cubes a unit can climb past.
        difficult_terrain: the open cubes that cost an extra 5 feet to walk into.
        hidden: the open cubes a unit takes for solid until it learns of them, such as a hidden
            pit.
    """

    name: str
    size: Cube
    solid: frozenset[Cube]
    climbable: frozenset[Cube]
    difficult_terrain: frozenset[Cube]
    hidden: frozenset[Cube]


class BoxData(typing.Protocol):
    """One box in a room data file: its corner nearest the room's corner and its size."""

    @property
    def corner(self) -> collections.abc.Sequence[int]:
        """The box's corner, across, along and up."""

    @property
    def size(self) -> collections.abc.Sequence[int]:
        """How many cubes across, along and up it is."""


class SolidBoxData(BoxData, typing.Protocol):
    """One box of solid cubes in a room data file."""

    @property
    def climbable(self) -> bool:
        """Whether a unit can climb past its cubes."""


class RoomData(typing.Protocol):
    """What the class generated from a room data file holds (base/datafiles/mixins/room.json)."""

    @property
    def name(self) -> str:
        """The room's name."""

    @property
    def size(self) -> collections.abc.Sequence[int]:
        """Across, along and up, in cubes."""

    @property
    def solid(self) -> collections.abc.Sequence[SolidBoxData]:
        """The boxes of solid cubes."""

    @property
    def difficult_terrain(self) -> collections.abc.Sequence[BoxData]:
        """The boxes of open cubes that cost an extra 5 feet to walk into."""

    @property
    def hidden(self) -> collections.abc.Sequence[BoxData]:
        """The boxes of open cubes units take for solid until they learn of them."""


def layout_from(data: RoomData) -> RoomLayout:
    """The layout a room's data file gives, with each box's cubes listed as the Room uses them."""
    solid: set[Cube] = set()
    climbable: set[Cube] = set()
    for box in data.solid:
        cubes = cubes_in(box.corner, box.size)
        solid |= cubes
        if box.climbable:
            climbable |= cubes
    return RoomLayout(
        data.name,
        (data.size[0], data.size[1], data.size[2]),
        frozenset(solid),
        frozenset(climbable),
        frozenset(
            cube for box in data.difficult_terrain for cube in cubes_in(box.corner, box.size)
        ),
        frozenset(cube for box in data.hidden for cube in cubes_in(box.corner, box.size)),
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
        known: for each unit's id, the hidden cubes it has learned of.
    """

    core: dataclasses.InitVar[base.lib.events.EventCore]
    layout: RoomLayout
    rules: base.lib.movement.MovementRules
    board: base.lib.events.Board = dataclasses.field(init=False)
    units: dict[str, base.lib.unit.Unit] = dataclasses.field(default_factory=dict, init=False)
    placements: dict[str, Placement] = dataclasses.field(default_factory=dict, init=False)
    cubes: dict[Cube, CubeContents] = dataclasses.field(default_factory=dict, init=False)
    known: dict[str, set[Cube]] = dataclasses.field(default_factory=dict, init=False)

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
        box, outside the box and the solid cubes."""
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
        """The open cubes in the room, outside box, within feet of it."""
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
        """True if cube is inside the room and isn't solid."""
        across, along, up = cube
        width, length, height = self.layout.size
        inside = 0 <= across < width and 0 <= along < length and 0 <= up < height
        return inside and cube not in self.layout.solid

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

    def floor_under(
        self, unit: base.lib.unit.Unit, corner: Cube, facing: Facing, as_known: bool
    ) -> int:
        """The height unit's box at corner would stand at: on top of the highest solid cube
        below any of its bottom cubes, or on the room's bottom, at 0, where there's none.

        Arguments:
            unit: whose box it is.
            corner: where the box's corner is.
            facing: which way its long side points.
            as_known: whether to go by what unit knows, taking the hidden cubes it hasn't
                learned of for solid, rather than by the room as it is.
        """
        unknown = self.layout.hidden - self.known[unit.board.board_id] if as_known else set()
        heights = [0]
        for cube in box_at(corner, unit.stats.room.body, facing):
            for below in range(cube[2] - 1, -1, -1):
                column_cube = (cube[0], cube[1], below)
                if column_cube in self.layout.solid or column_cube in unknown:
                    heights.append(below + 1)
                    break
        return max(heights)

    def step(
        self,
        unit: base.lib.unit.Unit,
        start: Place,
        end: Place,
        moved: base.lib.movement.Moved,
    ) -> tuple[int, str] | None:
        """The step from start to end that unit takes: its cost in feet and the speed it uses,
        chosen by the room's rules from the speeds that allow it; None if none does.

        A step that starts with nothing under the unit, as far as it knows, can only fly, at 5
        feet. One that starts on the ground can walk or fly, in the order of the unit's
        controller's speed_preferences. Walking costs 5 feet, 5 more into difficult terrain; a
        step up one cube is stairs or a slope, at no extra cost. A step up two or more is a climb
        past the solid cubes in front, which must all be climbable even for a unit with a
        climbing speed: by flying first, then by the climbing speed, at 5 feet, or by walking, at
        5 more for each cube climbed (PHB p.182), in the order of the unit's preferences. A climb
        needs no look at what's under the unit, since it's climbing what's in front of it; nor
        does a step that can fly when the unit would rather fly than walk.

        Arguments:
            unit: who steps.
            start: where its box is, corner and facing.
            end: where its box would be after the step.
            moved: what it has moved this turn before the step.
        """
        rise = end[0][2] - start[0][2]
        end_box = box_at(end[0], unit.stats.room.body, end[1])
        walking = FEET_PER_CUBE
        if end_box & self.layout.difficult_terrain:
            walking += FEET_PER_CUBE
        if rise > 1:
            walking += rise * FEET_PER_CUBE
        climbed = {
            (cube[0], cube[1], height)
            for cube in end_box
            for height in range(start[0][2], end[0][2])
        } & self.layout.solid
        preferences = unit.controller.settings.speed_preferences
        flying = (FEET_PER_CUBE, "flying")
        on_ground = by_preference([(walking, "walking"), flying], preferences)
        is_flying_enough = on_ground[0] == flying and self.rules.allows(
            unit.stats.room, moved, "flying", FEET_PER_CUBE
        )
        choices = [flying]
        if rise > 1 and climbed <= self.layout.climbable:
            choices = [
                flying,
                *by_preference([(FEET_PER_CUBE, "climbing"), (walking, "walking")], preferences),
            ]
        elif rise <= 1 and not is_flying_enough:
            if self.floor_under(unit, *start, True) == start[0][2]:
                choices = on_ground
        return self.rules.choose(
            [
                step
                for step in choices
                if self.rules.allows(unit.stats.room, moved, step[1], step[0])
            ]
        )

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

    def learn(self, unit: base.lib.unit.Unit, cubes: collections.abc.Iterable[Cube]) -> None:
        """unit learns of the hidden cubes among cubes, as when it falls through them."""
        self.known[unit.board.board_id].update(set(cubes) & self.layout.hidden)

    def fall_if_unsupported(self, unit: base.lib.unit.Unit) -> bool:
        """Drop unit to the floor if it isn't a flier and nothing is under it, as when it walks
        over a hidden pit: it learns of the hidden cubes it falls through, the fall is published,
        it lands, and
        it takes the book's falling damage, 1d6 bludgeoning for each 10 feet, at most 20d6, with
        the fall as its cause, so rules like Slow Fall can lower it. Returns whether it fell."""
        placement = self.placement_of(unit)
        floor = self.floor_under(unit, placement.corner, placement.facing, False)
        falls = not unit.is_flier() and placement.corner[2] > floor
        if falls:
            self.learn(
                unit,
                {
                    (cube[0], cube[1], height)
                    for cube in placement.occupies
                    for height in range(floor, placement.corner[2])
                },
            )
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
# What a path search tells two paths apart by: where the unit is, and what the room's rules say
# matters beyond the cost (MovementRules.remembered).
type SearchKey = tuple[Place, tuple[tuple[str, int], ...]]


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
        Cheapest first (Dijkstra's search), so the first goal reached is the cheapest. Two paths
        to one place are told apart by what the room's rules say matters beyond the cost, such as
        the feet each speed has left when speeds don't share them."""
        placement = self.room.placement_of(self.unit)
        start = (
            (placement.corner, placement.facing),
            self.room.rules.remembered(self.unit.movement.moved),
        )
        best = {start: (0, self.unit.movement)}
        came_from: dict[SearchKey, SearchKey] = {}
        order = itertools.count()
        waiting = [(0, next(order), start)]
        found: SearchKey | None = None
        while waiting and found is None:
            cost, _, here = heapq.heappop(waiting)
            if self.is_end(here[0], is_goal):
                found = here
            elif cost == best[here][0]:
                for there_place in self.next_places(here[0]):
                    step = self.step_cost(here[0], there_place, best[here][1])
                    if step is not None:
                        there = (there_place, self.room.rules.remembered(step[1].moved))
                        if cost + step[0] < best.get(there, (cost + step[0] + 1,))[0]:
                            best[there] = (cost + step[0], step[1])
                            came_from[there] = here
                            heapq.heappush(waiting, (cost + step[0], next(order), there))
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

    def step_cost(
        self, here: Place, there: Place, movement: base.lib.movement.Movement
    ) -> tuple[int, base.lib.movement.Movement] | None:
        """What a step from here to there counts as in the search, and where the unit's movement
        stands after it; None if none of the unit's speeds allows it. It counts its cost in feet,
        and PROVOKING_COST more if it would draw an opportunity attack the unit avoids. A step
        that doesn't fit in what's left of the turn is taken at the start of the next, with
        nothing moved yet, as the unit would then.

        Arguments:
            here: where the step starts.
            there: where it ends.
            movement: where the unit's movement stands along the path so far.
        """
        step = self.room.step(self.unit, here, there, movement.moved)
        if step is None or step[0] > movement.left:
            movement = base.lib.movement.Movement(self.unit.speed())
            step = self.room.step(self.unit, here, there, movement.moved)
        result: tuple[int, base.lib.movement.Movement] | None = None
        if step is not None and step[0] <= movement.left:
            counted = step[0]
            if self.avoids_provoking and self.provokes(self.box(here), self.box(there)):
                counted += PROVOKING_COST
            result = (counted, movement.after(step[1], step[0]))
        return result

    def next_places(self, here: Place) -> list[Place]:
        """Where the unit's box could go in one step from here, as the unit knows the room: any
        direction for a flier; for a walker, a step on the level, standing on what's there. Where
        the way on the level is open, it stands on what's under it, at most one cube down, so it
        doesn't walk into a drop it knows of. Where solid cubes block it, it goes up onto them: up
        one cube is stairs, and more is a climb, which step_cost allows only past climbable
        cubes."""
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
                standing = self.standing_after(level, new_facing)
                if standing is not None and standing >= corner[2] - 1:
                    steps.append(((level[0], level[1], standing), new_facing))
        return [step for step in steps if self.room.can_enter(self.unit, self.box(step), False)]

    def standing_after(self, level: Cube, facing: Facing) -> int | None:
        """The height a walker's box would stand at after a step on the level to level: on what's
        under it, if its box is open there; otherwise on top of what blocks it, the lowest height
        above where the box is open. None if nothing above is open either."""
        body = self.unit.stats.room.body
        height = level[2]
        while height < self.room.layout.size[2] and not all(
            self.room.is_open(cube) for cube in box_at((level[0], level[1], height), body, facing)
        ):
            height += 1
        result: int | None = None
        if height == level[2]:
            result = self.room.floor_under(self.unit, level, facing, True)
        elif height < self.room.layout.size[2]:
            result = height
        return result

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


def corners_to(
    found: SearchKey | None, start: SearchKey, came_from: dict[SearchKey, SearchKey]
) -> list[Cube]:
    """The corners of the path the search found to found, from start, following came_from back;
    empty if it found nothing, or found start itself."""
    corners: list[Cube] = []
    while found is not None and found != start:
        corners.insert(0, found[0][0])
        found = came_from[found]
    return corners
