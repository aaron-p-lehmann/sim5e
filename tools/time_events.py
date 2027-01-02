"""How fast the event core runs (base/docs/design/events.md, section 5, "A speed check early"):
attacks, and movement one cube at a time. Each is timed many times with random dice, and the rate
printed.

Until data files give units real abilities, the attacks borrow the tests' attack rules, longsword
and stand-ins (base/test/building.py, base/test/stand_ins.py). The movement is the real thing: a
unit walking through a room past enemies whose opportunity attacks watch every step, with
difficult terrain on every other square.

    python3 -m tools.time_events [COUNT]    COUNT attacks and COUNT moves, 10000 if not given
"""

import random
import sys
import time

import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.effects
import base.lib.events
import base.lib.fight
import base.lib.movement
import base.lib.room
import base.lib.unit
import base.test.building
import base.test.stand_ins

# How many cubes each timed move covers: 30 feet, a common speed
SQUARES_PER_MOVE = 6
# How many enemies in the fight watch each step for an opportunity attack, standing out of reach
WATCHERS = 7


def new_unit(
    core: base.lib.events.EventCore, name: str, seed: int, side: str
) -> base.lib.unit.Unit:
    """A Medium unit on side with plenty of hit points, so it lasts the whole run, and a speed
    that never runs out."""
    stats = base.lib.unit.UnitStats(
        name,
        10**9,
        15,
        {"constitution": 2},
        base.test.building.NO_DEFENSES,
        base.lib.unit.RoomStats(base.test.building.MEDIUM, {"walking": 10**9}, 5, False),
        base.test.building.LONGSWORD,
    )
    controller = base.test.building.new_controller()
    dice = base.lib.dice.RandomDice(random.Random(seed))
    return base.lib.unit.Unit(core, stats, controller, dice, side)


def attacks_per_second(count: int) -> float:
    """Make count attacks against a target with two reaction options and concentration,
    starting the target's turn after each so it gets its reaction back. Returns attacks per
    second."""
    core = base.test.building.new_core()
    attacker = new_unit(core, "attacker", 1, "party")
    target = new_unit(core, "target", 2, "monsters")
    room = base.test.building.new_room(core)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [attacker, target], room)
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
    """Make count moves of SQUARES_PER_MOVE cubes each, back and forth along a row of a room,
    with WATCHERS enemies two rows away, each with an opportunity attack watching every step, and
    difficult terrain on every other square. Returns cubes moved per second."""
    core = base.test.building.new_core()
    row = [(column, 0, 0) for column in range(SQUARES_PER_MOVE + 1)]
    room = base.test.building.new_room(
        core, (max(SQUARES_PER_MOVE + 1, WATCHERS), 3, 1), difficult_terrain=frozenset(row[::2])
    )
    mover = new_unit(core, "mover", 1, "party")
    room.place(mover, (0, 0, 0), base.lib.room.Facing.ALONG)
    watchers = [new_unit(core, f"watcher {place}", 2, "monsters") for place in range(WATCHERS)]
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [mover, *watchers], room)
    for place, watcher in enumerate(watchers):
        room.place(watcher, (place, 2, 0), base.lib.room.Facing.ALONG)
        option = base.lib.effects.OpportunityAttack(fight, room)
        watcher.add_subscription(base.lib.effects.Reaction(watcher, [option]))
    forward = [(column, 0, 0) for column in range(1, SQUARES_PER_MOVE + 1)]
    back = [(column, 0, 0) for column in range(SQUARES_PER_MOVE - 1, -1, -1)]
    mover.movement = base.lib.movement.Movement(10**9)
    started = time.perf_counter()
    for move in range(count):
        mover.move(room, back if move % 2 else forward, True)
    return count * SQUARES_PER_MOVE / (time.perf_counter() - started)


def main(arguments: list[str]) -> int:
    """Print the attacks per second and the squares moved per second. Returns the exit code."""
    count = int(arguments[0]) if arguments else 10000
    print(f"{attacks_per_second(count):.0f} attacks per second ({count} attacks)")
    print(
        f"{squares_per_second(count):.0f} squares moved per second ({count} moves of "
        f"{SQUARES_PER_MOVE} squares, {WATCHERS} watchers)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
