"""Controllers: what answers a unit's choices (base/docs/design/events.md, section 1). The rules
code asks; the controller answers. Choices that belong to one spell or feature, like when to cast
Shield, are settings of that spell's or feature's own subscription. The controller answers the
order of things that happen at once, and takes a unit's turn from the settings its data file
gives (base/docs/design/rooms_motion_and_controllers.md, section 8)."""

import collections.abc
import dataclasses
import typing

import base.lib.events

# The settings are the class built from a controller data file, which only mypy needs to know.
# fight.py and unit.py import this module, and a controller only names them in type hints.
if typing.TYPE_CHECKING:
    import base.lib.fight
    import base.lib.room
    import base.lib.unit
    import generated.base.datafiles.controllers.creature_controller

# The target preferences the controller can follow so far. A data file naming another gets an
# error when the controller is made, rather than in the middle of a fight.
BUILT_PREFERENCES = frozenset({"nearest", "lowest_hit_points"})


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class Controller:
    """The simulator's controller: it answers every choice itself, asking nobody, from its
    settings.

    Fields:
        settings: what its controller data file gives it, such as who it prefers to attack and
            whether it risks opportunity attacks.
    """

    settings: generated.base.datafiles.controllers.creature_controller.CreatureController

    def __post_init__(self) -> None:
        unbuilt = set(self.settings.target_preferences) - BUILT_PREFERENCES
        if unbuilt:
            raise ValueError(f"target preferences not built yet: {sorted(unbuilt)}")

    def order(  # pylint: disable=unused-argument
        self,
        event: base.lib.events.Event,
        listenings: list[base.lib.events.Listening],
        initiative: collections.abc.Sequence[base.lib.events.Subscriber],
    ) -> list[base.lib.events.Listening]:
        """The order things that happen at once are settled in, asked of whoever's turn it is:
        rules that need no choice first, then choices in initiative order from that unit's turn.

        Arguments:
            event: what is happening. The board asks for an order each time it delivers an event,
                so a controller could order differently by kind of event; this one orders every
                event the same way.
            listenings: every listening that will hear the event, in the order they started
                listening. The result holds the same listenings, reordered.
            initiative: the fight's units in initiative order, starting with the unit whose turn
                it is, so a choice's place in the result is its owner's place in this sequence.
                A choice whose owner isn't in it goes last.
        """
        rules, choices = base.lib.events.rules_and_choices(listenings)
        return rules + sorted(
            choices, key=lambda listening: initiative_order(listening, initiative)
        )

    def take_turn(self, unit: base.lib.unit.Unit, fight: base.lib.fight.Fight) -> None:
        """Take unit's turn: pick a target; if it isn't in reach, move along the cheapest path
        to somewhere it is; then, if it's in reach, attack it once with the melee attack.

        Arguments:
            unit: whose turn it is.
            fight: where the turn happens: its units are who there is to attack, and its room
                where they stand.
        """
        target = self.choose_target(unit, fight)
        if target is not None and not is_in_reach(fight.room, unit, target):
            unit.move(fight.room, self.path_into_reach(unit, fight.room, target), True)
        if target is not None and unit.has_hit_points() and is_in_reach(fight.room, unit, target):
            unit.attack(fight, target, unit.stats.melee_attack)

    def choose_target(
        self, unit: base.lib.unit.Unit, fight: base.lib.fight.Fight
    ) -> base.lib.unit.Unit | None:
        """The enemy with hit points left that unit's target preferences pick: each preference
        narrows the enemies in turn, one that picks out nobody is skipped, and a tie goes to the
        first in initiative order. None if there's no such enemy."""
        enemies = [
            other
            for other in fight.initiative
            if unit.is_enemy_of(other) and other.has_hit_points()
        ]
        for preference in self.settings.target_preferences:
            narrowed = narrow(unit, fight.room, enemies, preference)
            if narrowed:
                enemies = narrowed
        return enemies[0] if enemies else None

    def path_into_reach(
        self, unit: base.lib.unit.Unit, room: base.lib.room.Room, target: base.lib.unit.Unit
    ) -> list[base.lib.room.Cube]:
        """The cheapest path for unit to somewhere target is in its reach, going around what
        would draw an opportunity attack unless its settings say it risks them."""
        target_box = room.placement_of(target).occupies
        return room.path(
            unit,
            lambda box: room.box_distance(box, target_box) <= unit.stats.room.reach_feet,
            not self.settings.risks_opportunity_attacks,
        )


def is_in_reach(
    room: base.lib.room.Room, unit: base.lib.unit.Unit, target: base.lib.unit.Unit
) -> bool:
    """True if target is within unit's reach."""
    return room.distance(unit, target) <= unit.stats.room.reach_feet


def narrow(
    unit: base.lib.unit.Unit,
    room: base.lib.room.Room,
    enemies: list[base.lib.unit.Unit],
    preference: str,
) -> list[base.lib.unit.Unit]:
    """The enemies one target preference picks out, in the order given: the nearest to unit, or
    those with the lowest hit points.

    Arguments:
        unit: who is choosing.
        room: where everyone stands, for nearest.
        enemies: who to choose among.
        preference: one of BUILT_PREFERENCES.
    """
    if preference == "nearest":
        measure = {id(enemy): room.distance(unit, enemy) for enemy in enemies}
    else:
        measure = {id(enemy): enemy.hit_points.current for enemy in enemies}
    lowest = min(measure.values(), default=0)
    return [enemy for enemy in enemies if measure[id(enemy)] == lowest]


def initiative_order(
    listening: base.lib.events.Listening,
    initiative: collections.abc.Sequence[base.lib.events.Subscriber],
) -> int:
    """Where the listening's owner comes in initiative; after everyone if it isn't in it."""
    try:
        position = initiative.index(listening.subscription.owner)
    except ValueError:
        position = len(initiative)
    return position
