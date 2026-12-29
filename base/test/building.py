"""Builders the tests share: a core, units with scripted dice, the book's attack rules, a sword."""

import base.lib.attacks
import base.lib.controller
import base.lib.damage
import base.lib.dice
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
    nesting_limit: int, recorder: base.lib.events.PublicationRecorder | None = None
) -> base.lib.events.EventCore:
    """A core that orders listenings the way it does outside a fight, telling recorder, if
    given, of every publication."""
    return base.lib.events.EventCore(
        nesting_limit, base.lib.events.rules_then_choices, recorder
    )


def new_settings(go_on_past_nesting_limit: bool) -> base.lib.controller.ControllerSettings:
    """Controller settings with this answer."""
    return base.lib.controller.ControllerSettings(go_on_past_nesting_limit)


def new_unit(
    core: base.lib.events.EventCore,
    name: str,
    rolls: list[int],
    settings: base.lib.controller.ControllerSettings,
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
        base.lib.controller.Controller(settings),
        base.lib.dice.ScriptedDice(rolls),
    )
