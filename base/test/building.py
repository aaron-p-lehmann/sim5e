"""Builders the tests share: a core, units with scripted dice, the book's attack rules, a sword."""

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

# What a hit publishes, in order: the attack's three events, then the damage's two
HIT_EVENTS = ["AttackModifiers", "AttackRoll", "Attack", "DamageModifiers", "Damage"]

# Slashing 1d8 + 3, with +5 to hit
LONGSWORD = base.lib.attacks.Weapon(
    "longsword", True, 5, [base.lib.damage.DamagePart("slashing", 1, 8, 3)]
)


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
) -> base.lib.unit.Unit:
    """A unit with 20 hit points, armor class 15, +2 on every saving throw, no defenses, and dice
    that roll these rolls."""
    stats = base.lib.unit.UnitStats(
        name,
        20,
        15,
        {"constitution": 2, "dexterity": 2},
        base.lib.damage.Defenses(set(), set(), set()),
    )
    return base.lib.unit.Unit(
        core,
        stats,
        base.lib.controller.Controller(),
        base.lib.dice.ScriptedDice(rolls),
    )


def publications(log: base.lib.event_log.EventLog) -> list[base.lib.event_log.Publication]:
    """The log's publications, in order, leaving out listenings starting, stopping and hearing."""
    return [entry for entry in log.entries if isinstance(entry, base.lib.event_log.Publication)]


def kind_names(
    log: base.lib.event_log.EventLog, board: base.lib.events.Board | None = None
) -> list[str]:
    """The name of each published event's kind in log, in order: on one board, or on all of them,
    so a test can compare the log with a list of names."""
    return [
        type(entry.event).__name__
        for entry in publications(log)
        if board is None or entry.board_id == board.board_id
    ]
