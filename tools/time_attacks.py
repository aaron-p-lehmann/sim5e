"""How fast the prototype's event core runs: many attacks between two units with random dice, and
the attacks per second (base/docs/design/events.md, section 5, "A speed check early"). It borrows
the tests' attack rules and longsword (base/test/building.py) until data files hold them.

    python3 -m tools.time_attacks [COUNT]    COUNT attacks, 10000 if not given
"""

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


def new_unit(core: base.lib.events.EventCore, name: str, seed: int) -> base.lib.unit.Unit:
    """A unit with plenty of hit points, so it lasts the whole run."""
    stats = base.lib.unit.UnitStats(
        name,
        10**9,
        15,
        {"constitution": 2},
        base.lib.damage.Defenses(set(), set(), set()),
    )
    controller = base.lib.controller.Controller()
    return base.lib.unit.Unit(core, stats, controller, base.lib.dice.RandomDice(seed))


def attacks_per_second(count: int) -> float:
    """Make count attacks against a target with Shield, Uncanny Dodge and concentration, starting
    the target's turn after each so it gets its reaction back. Returns attacks per second."""
    core = base.test.building.new_core()
    attacker = new_unit(core, "attacker", 1)
    target = new_unit(core, "target", 2)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target])
    options: list[base.lib.effects.ReactionOption] = [
        base.lib.effects.ShieldReaction(True),
        base.lib.effects.UncannyDodge(True),
    ]
    target.add_subscription(base.lib.effects.Reaction(target, options))
    target.add_subscription(base.lib.effects.Bless(target, [target]))
    started = time.perf_counter()
    for _ in range(count):
        attacker.attack(fight, target, base.test.building.LONGSWORD)
        fight.start_turn(target)
    return count / (time.perf_counter() - started)


def main(arguments: list[str]) -> int:
    """Print the attacks per second. Returns the exit code."""
    count = int(arguments[0]) if arguments else 10000
    print(f"{attacks_per_second(count):.0f} attacks per second ({count} attacks)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
