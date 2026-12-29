"""Builders the tests share: a core, an event log tests can read, units with scripted dice, the
book's attack rules and a sword."""

import dataclasses

import base.lib.attacks
import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.event_log
import base.lib.events
import base.lib.unit

BOOK_RULES = base.lib.attacks.AttackRules(
    ties_hit=True, critical_from=20, natural_one_misses=True, critical_fumbles=False
)

# What a hit publishes, in order: the attack's modifiers on the attacker's board and the
# defense's on the target's, its adjudication on the attacker's board and then the target's, its
# outcome, then the damage's two events
HIT_EVENTS = [
    "AttackModifiers",
    "DefenseModifiers",
    "AttackAdjudication",
    "AttackAdjudication",
    "Attack",
    "DamageModifiers",
    "Damage",
]
# What a miss publishes, in order: the same attack events, then the Miss
MISS_EVENTS = [
    "AttackModifiers",
    "DefenseModifiers",
    "AttackAdjudication",
    "AttackAdjudication",
    "Attack",
    "Miss",
]

NO_DEFENSES = base.lib.damage.Defenses(frozenset(), frozenset(), frozenset())

# Slashing 1d8 + 3, with +5 to hit
LONGSWORD = base.lib.attacks.ToHitAttack(
    "longsword", True, 5, [base.lib.damage.DamagePart("slashing", 1, 8, 3)]
)


def check_hit(rules: base.lib.attacks.AttackRules, die: int, margin: int, hits: bool) -> None:
    """Check that rules settle an attack with this die and this margin (its total minus the armor
    class) the way the test expects. Base's tests and each campaign's use it on their own
    rules."""
    assert rules.hits(die, margin) is hits


def check_fumble(rules: base.lib.attacks.AttackRules, die: int, fumble: bool) -> None:
    """Check that rules count this die as a fumble, or not, as the test expects."""
    assert rules.is_fumble(die) is fumble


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
    rolls: list[int],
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
        base.lib.dice.ScriptedDice(rolls),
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
