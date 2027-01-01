"""How far a unit's speeds carry it in a turn (base/docs/design/rooms_motion_and_controllers.md,
section 5): the rules for switching between speeds, which a campaign can change, and the count of
feet a unit has moved, in all and by each speed. The Room asks these which speed a step uses."""

import collections.abc
import dataclasses
import typing


class Speeds(typing.Protocol):
    """A unit's speeds, as its stats give them (base/lib/unit.py's RoomStats)."""

    @property
    def speeds(self) -> collections.abc.Mapping[str, int]:
        """Each speed, in feet, by name."""

    @property
    def fastest(self) -> int:
        """The fastest of them, which caps the whole move."""


@dataclasses.dataclass(frozen=True, slots=True)
class Moved:
    """The feet a unit has moved this turn, in all and by each speed. Starts empty each turn.

    Fields:
        total: every foot moved, by any speed.
        by_speed: the feet moved by each speed, by its name ("walking", "flying", "climbing").
    """

    total: int = 0
    by_speed: frozendict[str, int] = frozendict()

    def after(self, speed: str, cost: int) -> Moved:
        """The count after a step that cost cost feet by speed."""
        by_speed = dict(self.by_speed)
        by_speed[speed] = by_speed.get(speed, 0) + cost
        return Moved(self.total + cost, frozendict(by_speed))


@dataclasses.dataclass(frozen=True, slots=True)
class Movement:
    """Where a unit's movement stands this turn: the feet it has left, and what it has moved.
    Set when its turn starts; before that, it has no feet left.

    Fields:
        left: how many feet it can still move this turn.
        moved: what it has moved this turn, which the room's rules check each speed against.
    """

    left: int = 0
    moved: Moved = Moved()

    def after(self, speed: str, cost: int) -> Movement:
        """Where the movement stands after a step that cost cost feet by speed."""
        return Movement(self.left - cost, self.moved.after(speed, cost))


@dataclasses.dataclass(frozen=True, slots=True)
class MovementRules:
    """How a unit's speeds share its movement, a setting tables house rule, like AttackRules.

    Fields:
        speeds_share_feet: the book's rule when True (PHB chapter 9, Movement and Position, Using
            Different Speeds): switching to a speed subtracts every foot moved so far from it,
            so a slow second speed can only be used early in a move. When False (Echo House),
            each speed counts only the feet moved by it, and the whole move is still capped at
            the fastest speed.
    """

    speeds_share_feet: bool

    def allows(self, speeds: Speeds, moved: Moved, speed: str, cost: int) -> bool:
        """True if speed can carry a step of cost feet, after moved.

        Arguments:
            speeds: the unit's speeds.
            moved: what the unit has moved this turn before the step.
            speed: the speed the step would use.
            cost: what the step costs, in feet.
        """
        used = moved.total if self.speeds_share_feet else moved.by_speed.get(speed, 0)
        return (
            used + cost <= speeds.speeds.get(speed, 0) and moved.total + cost <= speeds.fastest
        )

    def choose(self, allowed: list[tuple[int, str]]) -> tuple[int, str] | None:
        """Which of the allowed steps, each its cost and speed in the unit's order of preference,
        the unit takes; None if there are none. When speeds share feet, only the total matters,
        so the cheapest, the first of the cheapest on a tie. Otherwise the first, so a unit that
        would rather walk walks where it can and saves a slow flying speed for where it must
        fly."""
        result: tuple[int, str] | None = None
        if allowed and self.speeds_share_feet:
            result = min(allowed, key=lambda step: step[0])
        elif allowed:
            result = allowed[0]
        return result

    def remembered(self, moved: Moved) -> tuple[tuple[str, int], ...]:
        """What a path search has to tell apart, beyond where a unit is, when two paths reach the
        same place: nothing when speeds share feet, since the cheaper path is then always as good;
        otherwise the feet moved by each speed, since a path that saved a speed can do more."""
        result: tuple[tuple[str, int], ...] = ()
        if not self.speeds_share_feet:
            result = tuple(sorted(moved.by_speed.items()))
        return result


# The book's rule, for base and for any campaign that doesn't change it.
BOOK_RULES = MovementRules(speeds_share_feet=True)
