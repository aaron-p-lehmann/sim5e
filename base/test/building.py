"""Builders the tests share: a core, an event log tests can read, scripted dice and units that
roll them, the book's attack rules and a sword."""

import collections.abc
import dataclasses

import base.lib.attacks
import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.event_log
import base.lib.events
import base.lib.fight
import base.lib.unit

BOOK_RULES = base.lib.attacks.AttackRules(
    hit_margin=0, critical_from=20
)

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
# What a natural 1 publishes, in order: the roll's events, the fumble on the attacker's board in
# place of the adjudication, then the Miss on both boards
NATURAL_ONE_EVENTS = ROLL_EVENTS + [
    "Fumble",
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


def check_hit(rules: base.lib.attacks.AttackRules, die: int, margin: int, hits: bool) -> None:
    """Check that rules settle an attack with this die and this margin (its total minus the armor
    class) the way the test expects. Base's tests and each campaign's use it on their own
    rules."""
    assert rules.hits(die, margin) is hits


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


def new_unit(
    core: base.lib.events.EventCore,
    name: str,
    rolls: tuple[int, ...],
    hit_point_maximum: int = 20,
    defenses: base.lib.damage.Defenses = NO_DEFENSES,
) -> base.lib.unit.Unit:
    """A unit with armor class 15, +2 on every saving throw, and dice that roll these rolls. It
    has 20 hit points unless hit_point_maximum says otherwise, for a test whose damage would
    otherwise drop it to 0, and no resistances, vulnerabilities or immunities unless defenses
    gives them."""
    stats = base.lib.unit.UnitStats(
        name,
        hit_point_maximum,
        15,
        {"constitution": 2, "dexterity": 2},
        defenses,
    )
    return base.lib.unit.Unit(
        core,
        stats,
        base.lib.controller.Controller(),
        ScriptedDice(rolls),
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
    """A fight between an attacker and a target with these rolls, with a log of every
    publication."""
    log = TestRecorder()
    core = new_core(log)
    attacker = new_unit(core, "attacker", attacker_rolls)
    target = new_unit(core, "target", target_rolls)
    fight = base.lib.fight.Fight(core, BOOK_RULES, [attacker, target])
    return fight, log
