"""Tests of base/lib/controller.py's turn-taking: choosing a target, getting into reach and
attacking, from the controller's settings. The order it puts choices in is tested in
test_fight.py."""

import pytest

import base.lib.controller
import base.lib.fight
import base.lib.room
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.fight]

ALONG = base.lib.room.Facing.ALONG


def new_battle(
    places: dict[str, tuple[base.lib.room.Cube, str]],
    controller: base.lib.controller.Controller | None = None,
    rolls: tuple[int, ...] = (),
) -> tuple[base.lib.fight.Fight, dict[str, base.lib.unit.Unit], base.test.building.TestRecorder]:
    """A fight in new_room's room with a unit of each name at its corner on its side, in the
    order given, the first one controlled by controller and rolling rolls.

    Arguments:
        places: each unit's name, with its corner and side.
        controller: the first unit's controller, if not the creature controller.
        rolls: the first unit's dice.
    """
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    room = base.test.building.new_room(core)
    units: dict[str, base.lib.unit.Unit] = {}
    for name, (corner, side) in places.items():
        first = not units
        units[name] = base.test.building.new_unit(
            core,
            name,
            rolls if first else (),
            side=side,
            controller=controller if first else None,
        )
        room.place(units[name], corner, ALONG)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, list(units.values()), room)
    return fight, units, log


def test_a_preference_not_built_yet_is_refused_when_the_controller_is_made() -> None:
    with pytest.raises(ValueError, match="not built yet: \\['concentrating'\\]"):
        base.test.building.new_controller(("nearest", "concentrating"))


def test_choose_target_takes_the_nearest_enemy_with_hit_points() -> None:
    """The nearest enemy with hit points left, passing over an ally and a fallen enemy."""
    fight, units, _ = new_battle(
        {
            "fighter": ((0, 0, 0), "party"),
            "cleric": ((1, 0, 0), "party"),
            "fallen": ((0, 1, 0), "monsters"),
            "near": ((3, 0, 0), "monsters"),
            "far": ((6, 0, 0), "monsters"),
        }
    )
    units["fallen"].hit_points.lose(20)
    controller = units["fighter"].controller
    assert controller.choose_target(units["fighter"], fight) is units["near"]


def test_choose_target_narrows_by_each_preference_in_turn() -> None:
    """Lowest hit points first, then nearest among those tied."""
    controller = base.test.building.new_controller(("lowest_hit_points", "nearest"))
    fight, units, _ = new_battle(
        {
            "fighter": ((0, 0, 0), "party"),
            "hurt far": ((6, 0, 0), "monsters"),
            "hurt near": ((4, 0, 0), "monsters"),
            "healthy": ((1, 0, 0), "monsters"),
        },
        controller,
    )
    units["hurt far"].hit_points.lose(10)
    units["hurt near"].hit_points.lose(10)
    assert controller.choose_target(units["fighter"], fight) is units["hurt near"]


def test_choose_target_breaks_a_tie_by_initiative_and_finds_nobody_without_enemies() -> None:
    """Two enemies at the same distance: the first in initiative order is chosen."""
    fight, units, _ = new_battle(
        {
            "fighter": ((2, 2, 0), "party"),
            "first": ((4, 2, 0), "monsters"),
            "second": ((0, 2, 0), "monsters"),
        }
    )
    controller = units["fighter"].controller
    assert controller.choose_target(units["fighter"], fight) is units["first"]
    assert controller.choose_target(units["first"], fight) is units["fighter"]
    units["fighter"].hit_points.lose(20)
    assert controller.choose_target(units["first"], fight) is None


@pytest.mark.parametrize(
    ("preference", "expected"),
    [("nearest", ["near"]), ("lowest_hit_points", ["hurt", "also hurt"])],
)
def test_narrow_picks_out_the_nearest_or_the_lowest_hit_points(
    preference: str, expected: list[str]
) -> None:
    """Nearest picks the one closest; lowest hit points keeps every enemy tied for it, in order."""
    fight, units, _ = new_battle(
        {
            "fighter": ((0, 0, 0), "party"),
            "near": ((1, 0, 0), "monsters"),
            "hurt": ((5, 0, 0), "monsters"),
            "also hurt": ((7, 0, 0), "monsters"),
        }
    )
    units["hurt"].hit_points.lose(5)
    units["also hurt"].hit_points.lose(5)
    enemies = [units["near"], units["hurt"], units["also hurt"]]
    narrowed = base.lib.controller.narrow(units["fighter"], fight.room, enemies, preference)
    assert [unit.stats.name for unit in narrowed] == expected


def test_is_in_reach_compares_distance_with_reach() -> None:
    fight, units, _ = new_battle(
        {
            "fighter": ((0, 0, 0), "party"),
            "next": ((1, 1, 0), "monsters"),
            "away": ((2, 0, 0), "monsters"),
        }
    )
    assert base.lib.controller.is_in_reach(fight.room, units["fighter"], units["next"])
    assert not base.lib.controller.is_in_reach(fight.room, units["fighter"], units["away"])


def test_path_into_reach_ends_next_to_the_target() -> None:
    fight, units, _ = new_battle(
        {"fighter": ((0, 0, 0), "party"), "goblin": ((5, 0, 0), "monsters")}
    )
    controller = units["fighter"].controller
    path = controller.path_into_reach(units["fighter"], fight.room, units["goblin"])
    assert path[-1] == (4, 0, 0)


def test_take_turn_moves_into_reach_and_attacks_once() -> None:
    """The fighter walks 20 feet to the goblin and hits it once (a 15, then a 6 for damage)."""
    fight, units, log = new_battle(
        {"fighter": ((0, 0, 0), "party"), "goblin": ((5, 0, 0), "monsters")},
        rolls=(15, 6),
    )
    fight.start_turn(units["fighter"])
    units["fighter"].controller.take_turn(units["fighter"], fight)
    assert fight.room.placement_of(units["fighter"]).corner == (4, 0, 0)
    assert units["goblin"].hit_points.current == 11
    assert log.kind_names().count("AttackModifiers") == 1


def test_take_turn_attacks_without_moving_when_in_reach() -> None:
    fight, units, log = new_battle(
        {"fighter": ((0, 0, 0), "party"), "goblin": ((1, 0, 0), "monsters")},
        rolls=(15, 6),
    )
    fight.start_turn(units["fighter"])
    units["fighter"].controller.take_turn(units["fighter"], fight)
    assert "LeavingCube" not in log.kind_names()
    assert units["goblin"].hit_points.current == 11


def test_take_turn_moves_but_does_not_attack_when_out_of_movement() -> None:
    fight, units, log = new_battle(
        {"fighter": ((0, 0, 0), "party"), "goblin": ((9, 0, 0), "monsters")}
    )
    fight.start_turn(units["fighter"])
    units["fighter"].controller.take_turn(units["fighter"], fight)
    assert fight.room.placement_of(units["fighter"]).corner == (6, 0, 0)
    assert "AttackModifiers" not in log.kind_names()


def test_take_turn_does_nothing_with_no_enemy() -> None:
    fight, units, log = new_battle({"fighter": ((0, 0, 0), "party")})
    fight.start_turn(units["fighter"])
    units["fighter"].controller.take_turn(units["fighter"], fight)
    assert log.kind_names() == ["TurnStart"]
