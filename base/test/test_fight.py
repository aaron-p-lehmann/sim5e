"""Tests of base/lib/fight.py and base/lib/controller.py: turns, and the order a turn's
controller puts choices in."""

import dataclasses

import pytest

import base.lib.event_kinds
import base.lib.events
import base.lib.fight
import base.lib.movement
import base.lib.unit
import base.test.building

pytestmark = [pytest.mark.fight]


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class HearsTurnStartAsReaction(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A choice that hears every turn start on one unit's board and keeps it in heard, so a test
    can see the order choices on one board are put in."""

    is_choice = True

    board: base.lib.events.Board
    heard: list[base.lib.event_kinds.TurnStart] = dataclasses.field(
        default_factory=list, init=False
    )

    def start(self) -> None:
        self.listen(self.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def turn_start(self, event: base.lib.event_kinds.TurnStart) -> bool:
        """Keep the turn start, and go on listening."""
        self.heard.append(event)
        return True


def test_choices_in_one_event_go_in_initiative_order_from_whose_turn_it_is() -> None:
    """Three units' choices on one board, started out of order, are ordered by the controller of
    whose turn it is: that unit first, then the rest in initiative order."""
    core = base.test.building.new_core()
    first, second, third = [
        base.test.building.new_unit(core, name, ()) for name in ("first", "second", "third")
    ]
    room = base.test.building.new_room(core)
    fight = base.lib.fight.Fight(core, base.test.building.BOOK_RULES, [first, second, third], room)
    for unit in (third, first, second):
        unit.add_subscription(HearsTurnStartAsReaction(unit, second.board))
    listenings = [
        listening
        for listening in second.board.listenings
        if isinstance(listening.subscription, HearsTurnStartAsReaction)
    ]
    fight.start_turn(second)
    ordered = core.order_chooser(base.lib.event_kinds.TurnStart(second), listenings)
    assert [listening.subscription.owner for listening in ordered] == [second, third, first]


def test_a_choice_whose_owner_is_not_in_the_fight_goes_last() -> None:
    """A unit outside the initiative order, such as one not yet in the fight, has its choice
    ordered after every unit in it."""
    core = base.test.building.new_core()
    first, second = [base.test.building.new_unit(core, name, ()) for name in ("first", "second")]
    outsider = base.test.building.new_unit(core, "outsider", ())
    fight = base.lib.fight.Fight(
        core, base.test.building.BOOK_RULES, [first, second], base.test.building.new_room(core)
    )
    for unit in (outsider, second, first):
        unit.add_subscription(HearsTurnStartAsReaction(unit, first.board))
    fight.start_turn(first)
    ordered = core.order_chooser(base.lib.event_kinds.TurnStart(first), first.board.listenings)
    assert [listening.subscription.owner for listening in ordered] == [first, second, outsider]


def test_start_turn_gives_the_unit_its_speed_to_move() -> None:
    fight, _ = base.test.building.new_fight(())
    attacker = fight.initiative[0]
    fight.start_turn(attacker)
    assert attacker.movement.left == 30


def test_take_turn_starts_the_turn_and_has_the_controller_take_it() -> None:
    """The attacker, next to the target, hits it with a 15 and a 6 for damage."""
    fight, log = base.test.building.new_fight((15, 6))
    attacker, target = fight.initiative
    fight.take_turn(attacker)
    assert log.kind_names()[0] == "TurnStart"
    assert target.hit_points.current == 11
