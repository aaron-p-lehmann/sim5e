"""How fast the event core runs (base/docs/design/events.md, section 5, "A speed check early"):
attacks, and movement one square at a time. Each is timed many times with random dice, and the
rate printed.

Until data files give units real abilities, the attacks borrow the tests' attack rules, longsword
and stand-ins (base/test/building.py, base/test/stand_ins.py). There's no movement code yet, so
the movement here is stand-in events, defined below, published the way events.md plans: a
move_attempt and a move for the whole movement, and a step_attempt and a step for each square,
heard by the kinds of rule that will listen for them.

    python3 -m tools.time_events [COUNT]    COUNT attacks and COUNT moves, 10000 if not given
"""

import dataclasses
import random
import sys
import time

import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.effects
import base.lib.events
import base.lib.fight
import base.lib.unit
import base.test.building
import base.test.stand_ins

# How many squares each timed move covers: 30 feet, a common speed
SQUARES_PER_MOVE = 6
# How many other units in the fight watch each step, as each would for an opportunity attack
WATCHERS = 7
# How many areas watch each step for their edge, as Spirit Guardians or Moonbeam would
AREAS = 2

type Square = tuple[int, int]


@dataclasses.dataclass(frozen=True)
class MoveAttempt(base.lib.events.Event):
    """A stand-in for move_attempt: a whole movement is about to start."""

    mover: base.lib.events.Subscriber
    path: tuple[Square, ...]


@dataclasses.dataclass(frozen=True)
class Move(base.lib.events.Event):
    """A stand-in for move: a whole movement happens."""

    mover: base.lib.events.Subscriber
    path: tuple[Square, ...]


@dataclasses.dataclass(frozen=True)
class StepAttempt(base.lib.events.Event):
    """A stand-in for step_attempt: the mover is about to leave one square for the next."""

    mover: base.lib.events.Subscriber
    from_square: Square
    to_square: Square
    costs: list[int]


@dataclasses.dataclass(frozen=True)
class Step(base.lib.events.Event):
    """A stand-in for step: the mover has moved one square."""

    mover: base.lib.events.Subscriber
    from_square: Square
    to_square: Square


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class WatchesForLeavingReach(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """Stands in for an opportunity attack: hears every step, and keeps each one that leaves the
    watcher's reach in provoked, without attacking."""

    board: base.lib.events.Board
    square: Square
    provoked: list[Step] = dataclasses.field(default_factory=list, init=False)

    def start(self) -> None:
        self.listen(self.board, Step, self.step)

    def is_within_reach(self, square: Square) -> bool:
        """True if square is next to the watcher's square, or on it."""
        return max(abs(square[0] - self.square[0]), abs(square[1] - self.square[1])) <= 1

    def step(self, event: Step) -> bool:
        """Keep the step if it leaves the watcher's reach, and go on listening."""
        if self.is_within_reach(event.from_square) and not self.is_within_reach(event.to_square):
            self.provoked.append(event)
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class WatchesForAnEdge(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """Stands in for an area: hears every step, and keeps each one that enters the area in
    entered."""

    board: base.lib.events.Board
    squares: frozenset[Square]
    entered: list[Step] = dataclasses.field(default_factory=list, init=False)

    def start(self) -> None:
        self.listen(self.board, Step, self.step)

    def step(self, event: Step) -> bool:
        """Keep the step if it enters the area, and go on listening."""
        if event.to_square in self.squares and event.from_square not in self.squares:
            self.entered.append(event)
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ChargesDifficultTerrain(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """Stands in for difficult terrain: hears every step attempt and adds 5 feet to the cost of
    one into its squares."""

    board: base.lib.events.Board
    squares: frozenset[Square]

    def start(self) -> None:
        self.listen(self.board, StepAttempt, self.step_attempt)

    def step_attempt(self, event: StepAttempt) -> bool:
        """Add to the step's cost if it goes into difficult terrain, and go on listening."""
        if event.to_square in self.squares:
            event.costs.append(5)
        return True


def new_unit(core: base.lib.events.EventCore, name: str, seed: int) -> base.lib.unit.Unit:
    """A unit with plenty of hit points, so it lasts the whole run."""
    stats = base.lib.unit.UnitStats(
        name, 10**9, 15, {"constitution": 2}, base.test.building.NO_DEFENSES
    )
    controller = base.lib.controller.Controller()
    dice = base.lib.dice.RandomDice(random.Random(seed))
    return base.lib.unit.Unit(core, stats, controller, dice)


def attacks_per_second(count: int) -> float:
    """Make count attacks against a target with two reaction options and concentration,
    starting the target's turn after each so it gets its reaction back. Returns attacks per
    second."""
    core = base.test.building.new_core()
    attacker = new_unit(core, "attacker", 1)
    target = new_unit(core, "target", 2)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    options: list[base.lib.effects.ReactionOption] = [
        base.test.stand_ins.RaisesArmorClassAsReaction(),
        base.test.stand_ins.HalvesAttackAsReaction(True),
    ]
    target.add_subscription(base.lib.effects.Reaction(target, options))
    target.add_subscription(base.test.stand_ins.HoldsConcentration(target))
    started = time.perf_counter()
    for _ in range(count):
        attacker.attack(fight, target, base.test.building.LONGSWORD)
        fight.start_turn(target)
    return count / (time.perf_counter() - started)


def squares_per_second(count: int) -> float:
    """Make count moves of SQUARES_PER_MOVE squares each on a fight's board, with WATCHERS
    watching every step for leaving their reach, AREAS watching for their edges, and difficult
    terrain on every other square. Returns squares moved per second."""
    core = base.test.building.new_core()
    board = core.new_board("fight", "fight")
    owner = base.lib.events.Subscriber()
    mover = base.lib.events.Subscriber()
    path = tuple((column, 0) for column in range(SQUARES_PER_MOVE + 1))
    for place in range(WATCHERS):
        owner.add_subscription(WatchesForLeavingReach(owner, board, (place, 1)))
    for place in range(AREAS):
        owner.add_subscription(WatchesForAnEdge(owner, board, frozenset({(place * 3, 0)})))
    rough = frozenset(path[::2])
    owner.add_subscription(ChargesDifficultTerrain(owner, board, rough))
    started = time.perf_counter()
    for _ in range(count):
        board.publish(MoveAttempt(mover, path))
        board.publish(Move(mover, path))
        for from_square, to_square in zip(path, path[1:]):
            board.publish(StepAttempt(mover, from_square, to_square, [5]))
            board.publish(Step(mover, from_square, to_square))
    return count * SQUARES_PER_MOVE / (time.perf_counter() - started)


def main(arguments: list[str]) -> int:
    """Print the attacks per second and the squares moved per second. Returns the exit code."""
    count = int(arguments[0]) if arguments else 10000
    print(f"{attacks_per_second(count):.0f} attacks per second ({count} attacks)")
    print(
        f"{squares_per_second(count):.0f} squares moved per second ({count} moves of "
        f"{SQUARES_PER_MOVE} squares, {WATCHERS} watchers, {AREAS} areas)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
