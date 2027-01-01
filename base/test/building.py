"""Builders the tests share: a core, an event log tests can read, scripted dice and units that
roll them, rooms to put them in, the book's attack rules and a sword, and small data files
written for one test."""

import collections.abc
import dataclasses
import json
import pathlib
import typing

import base.lib.attacks
import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.event_kinds
import base.lib.event_log
import base.lib.events
import base.lib.fight
import base.lib.movement
import base.lib.room
import base.lib.unit
import generated.base.datafiles.controllers

BOOK_RULES = base.lib.attacks.AttackRules(hit_margin=0)

# The attack's events before its outcome: the attack's modifiers on the attacker's board and the
# defense's on the target's, then its dice on the attacker's board and the chosen die on the
# target's
ROLL_EVENTS = [
    "AttackModifiers",
    "DefenseModifiers",
    "AttackCheckOrSave",
    "AttackCheckOrSave",
]
# What a hit publishes, in order: the roll's events, its adjudication on the attacker's board and
# then the target's, the PotentialHit on both, then the damage's two events
HIT_EVENTS = ROLL_EVENTS + [
    "AttackAdjudication",
    "AttackAdjudication",
    "PotentialHit",
    "PotentialHit",
    "DamageModifiers",
    "Damage",
]
# What a miss publishes, in order: the roll's events, its adjudication, then the Miss on the
# attacker's board and then the target's
MISS_EVENTS = ROLL_EVENTS + [
    "AttackAdjudication",
    "AttackAdjudication",
    "Miss",
    "Miss",
]
# What a natural 1 publishes, in order: the roll's events, then the Miss on both boards with no
# adjudication
NATURAL_ONE_EVENTS = ROLL_EVENTS + [
    "Miss",
    "Miss",
]
# What a critical hit publishes, in order: the roll's events, the PotentialHit on both boards with
# no adjudication, then the damage's two events
CRITICAL_HIT_EVENTS = ROLL_EVENTS + [
    "PotentialHit",
    "PotentialHit",
    "DamageModifiers",
    "Damage",
]

NO_DEFENSES = base.lib.damage.Defenses(frozenset(), frozenset(), frozenset())


@dataclasses.dataclass(frozen=True, slots=True)
class ScriptedDice(base.lib.dice.Dice):
    """Dice that give the rolls they were given, in order, so a test knows every roll.

    Fields:
        rolls: every roll the test needs, in the order they're rolled.
        remaining: the rolls not yet given. Set once, when the dice are made; it moves on with
            each roll, as RandomDice's generator does.
    """

    rolls: tuple[int, ...]
    remaining: collections.abc.Iterator[int] = dataclasses.field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        # The dataclasses documentation's way to set a field of a frozen class when it's made
        object.__setattr__(self, "remaining", iter(self.rolls))

    def roll(self, sides: int) -> int:
        """The next scripted roll. Raises ValueError if there's none left, or if it can't come up
        on a die with this many sides."""
        try:
            rolled = next(self.remaining)
        except StopIteration as error:
            raise ValueError(f"No scripted roll left for a d{sides}") from error
        if not 1 <= rolled <= sides:
            raise ValueError(f"A d{sides} can't roll {rolled}")
        return rolled


# Slashing 1d8 + 3, with +5 to hit
LONGSWORD = base.lib.attacks.ToHitAttack(
    "longsword", True, 5, [base.lib.damage.DamagePart("slashing", 1, 8, 3)]
)


def describe_entry(entry: base.lib.event_log.LogEntry) -> tuple[str, str, int, str, str]:
    """An event log entry as plain values a test can compare: its kind, board, depth, the class
    of the subscription it's about (empty for a publication), and what else it says: the kind of
    event, and whether a start was held or a hearing goes on."""
    match entry:
        case base.lib.event_log.Publication():
            about = ("", type(entry.event).__name__)
        case base.lib.event_log.ListeningStart():
            held = "held" if entry.is_held else "not held"
            about = (type(entry.subscription).__name__, f"{entry.kind.__name__}, {held}")
        case base.lib.event_log.ListeningStop():
            about = (type(entry.subscription).__name__, entry.kind.__name__)
        case base.lib.event_log.Hearing():
            goes_on = "goes on" if entry.goes_on else "stops"
            about = (type(entry.subscription).__name__, f"{type(entry.event).__name__}, {goes_on}")
    return (type(entry).__name__, entry.board_id, entry.depth, *about)


def new_core(
    recorder: base.lib.events.Recorder | None = None,
) -> base.lib.events.EventCore:
    """A core that orders listenings the way it does outside a fight, telling recorder, if
    given, of everything that happens on its boards."""
    if recorder is None:
        recorder = base.lib.events.NoRecorder()
    return base.lib.events.EventCore(base.lib.events.rules_then_choices, recorder)


# A target preference a controller's data file can name
type Preference = typing.Literal["nearest", "lowest_hit_points", "concentrating", "last_attacker"]
# A speed, as the data files name it
type Speed = typing.Literal["walking", "flying", "swimming", "climbing", "burrowing"]

# A Medium creature's box by the book: one cube
MEDIUM = base.lib.room.Body(1, 1, 1)


def new_controller(
    target_preferences: tuple[Preference, ...] = ("nearest",),
    risks_opportunity_attacks: bool = False,
    speed_preferences: tuple[Speed, ...] | None = None,
) -> base.lib.controller.Controller:
    """A controller with the creature controller's settings, changed where a test says.

    Arguments:
        target_preferences: who it prefers to attack, in order.
        risks_opportunity_attacks: whether its paths may leave an enemy's reach.
        speed_preferences: the speeds it would rather move by, in order, if not the creature
            controller's.
    """
    settings = generated.base.datafiles.controllers.CreatureController(
        target_preferences=target_preferences,
        risks_opportunity_attacks=risks_opportunity_attacks,
    )
    if speed_preferences is not None:
        settings = dataclasses.replace(settings, speed_preferences=speed_preferences)
    return base.lib.controller.Controller(settings)


def new_unit(  # pylint: disable=too-many-arguments
    core: base.lib.events.EventCore,
    name: str,
    rolls: tuple[int, ...],
    hit_point_maximum: int = 20,
    defenses: base.lib.damage.Defenses = NO_DEFENSES,
    *,
    side: str = "party",
    body: base.lib.room.Body = MEDIUM,
    speeds: dict[str, int] | None = None,
    controller: base.lib.controller.Controller | None = None,
    enters_occupied_cubes: bool = False,
) -> base.lib.unit.Unit:
    """A unit with armor class 15, +2 on every saving throw, a longsword with a 5-foot reach, and
    dice that roll these rolls. It has 20 hit points unless hit_point_maximum says otherwise, for
    a test whose damage would otherwise drop it to 0, and no resistances, vulnerabilities or
    immunities unless defenses gives them. It's a Medium walker with a 30-foot speed on the
    party's side, controlled by the creature controller, unless a test says otherwise."""
    stats = base.lib.unit.UnitStats(
        name,
        hit_point_maximum,
        15,
        {"constitution": 2, "dexterity": 2},
        defenses,
        base.lib.unit.RoomStats(
            body, {"walking": 30} if speeds is None else speeds, 5, enters_occupied_cubes
        ),
        LONGSWORD,
    )
    return base.lib.unit.Unit(
        core,
        stats,
        new_controller() if controller is None else controller,
        ScriptedDice(rolls),
        side,
    )


def new_room(  # pylint: disable=too-many-arguments
    core: base.lib.events.EventCore,
    size: base.lib.room.Cube = (10, 10, 4),
    *,
    solid: frozenset[base.lib.room.Cube] = frozenset(),
    climbable: frozenset[base.lib.room.Cube] = frozenset(),
    difficult_terrain: frozenset[base.lib.room.Cube] = frozenset(),
    hidden: frozenset[base.lib.room.Cube] = frozenset(),
    rules: base.lib.movement.MovementRules = base.lib.movement.BOOK_RULES,
) -> base.lib.room.Room:
    """A room of this size, 10 by 10 cubes and 4 high unless a test says otherwise, empty, with
    its bottom for ground, unless a test gives it solid cubes, difficult terrain or hidden cubes,
    and the book's movement rules unless it gives others. Climbable cubes count as solid too."""
    layout = base.lib.room.RoomLayout(
        "room", size, solid | climbable, climbable, difficult_terrain, hidden
    )
    return base.lib.room.Room(core, layout, rules)


def ground(
    size: base.lib.room.Cube, height: int, holes: frozenset[tuple[int, int]] = frozenset()
) -> frozenset[base.lib.room.Cube]:
    """Solid ground height cubes deep across a room of this size, but for the columns at holes,
    which are pits down to the room's bottom."""
    return frozenset(
        (across, along, up)
        for across in range(size[0])
        for along in range(size[1])
        for up in range(height)
        if (across, along) not in holes
    )


@dataclasses.dataclass(slots=True, eq=False)
class TestRecorder(base.lib.event_log.EventLog):
    """An event log with ways for tests to read it, so the production log needs none."""

    __test__ = False  # pytest would otherwise try to collect it as a test class

    def publications(self) -> list[base.lib.event_log.Publication]:
        """The publications, in order, leaving out listenings starting, stopping and hearing."""
        return [
            entry for entry in self.entries if isinstance(entry, base.lib.event_log.Publication)
        ]

    def kind_names(self, board: base.lib.events.Board | None = None) -> list[str]:
        """The name of each published event's kind, in order: on one board, or on all of them, so
        a test can compare the log with a list of names."""
        return [
            type(entry.event).__name__
            for entry in self.publications()
            if board is None or entry.board_id == board.board_id
        ]


def new_fight(
    attacker_rolls: tuple[int, ...],
    target_rolls: tuple[int, ...] = (),
) -> tuple[base.lib.fight.Fight, TestRecorder]:
    """A fight between an attacker and a target with these rolls, side by side in a room, with
    a log of every publication."""
    log = TestRecorder()
    core = new_core(log)
    attacker = new_unit(core, "attacker", attacker_rolls)
    target = new_unit(core, "target", target_rolls, side="monsters")
    room = new_room(core)
    room.place(attacker, (0, 0, 0), base.lib.room.Facing.ALONG)
    room.place(target, (1, 0, 0), base.lib.room.Facing.ALONG)
    fight = base.lib.fight.Fight(core, BOOK_RULES, [attacker, target], room)
    return fight, log


def published(log: TestRecorder) -> list[tuple[str, str]]:
    """Each publication's kind of event and the board it went on, in order, for a test to
    compare."""
    return [(type(entry.event).__name__, entry.board_id) for entry in log.publications()]


def longsword_defense(
    attacker: base.lib.unit.Unit, target: base.lib.unit.Unit, critical_from: int = 20
) -> base.lib.event_kinds.DefenseModifiers:
    """The modifiers of a longsword attack from attacker on target, built by hand with nothing
    gathered, and the defense that holds them."""
    modifiers = base.lib.event_kinds.AttackModifiers(
        attacker,
        target,
        LONGSWORD,
        BOOK_RULES,
        base.lib.dice.RollGathering([5], [], []),
        critical_from,
    )
    return base.lib.event_kinds.DefenseModifiers(modifiers, [])


# The roll's modifiers for a longsword with nothing else: +5, no advantage or disadvantage
LONGSWORD_ROLL = base.lib.dice.RollModifiers((5,), (), ())


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ListensForNothing(base.lib.events.Subscription[base.lib.events.Subscriber]):
    """A subscription that listens for nothing, for a test that needs one to put in an event's
    list, such as a source of advantage or a rule asking for a reroll."""

    def start(self) -> None:
        """Nothing to listen for."""


def write_files(folder: pathlib.Path, files: collections.abc.Mapping[str, object]) -> None:
    """Write each data file or schema file, by its path from folder, into folder, so a test reads
    small files of its own rather than the repo's.

    Arguments:
        folder: where the files go, which a test's loader reads from.
        files: each file's path from folder, and what it holds.
    """
    for name, values in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values), encoding="utf-8")
