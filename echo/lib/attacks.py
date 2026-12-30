"""Echo House's attack rules (echo/docs/design/house_rules.md, "Attacks"): critical hits and
critical fumbles are both confirmed by a second attack roll. The rules listen to base's attack
events, so base needs no hooks of its own for them: each unit in an Echo House fight gets both
subscriptions."""

import dataclasses

import base.lib.dice
import base.lib.event_kinds
import base.lib.events
import base.lib.unit


def is_confirming_hit(
    attacker: base.lib.unit.Unit,
    defense: base.lib.event_kinds.DefenseModifiers,
    roll: base.lib.dice.RollModifiers,
) -> bool:
    """Make the confirming roll and say whether it hits: a new d20 with the first roll's
    advantage or disadvantage, plus the first roll's bonuses, against the armor class the first
    roll's defense gathered, settled by the fight's rules. Nothing is published for it.

    Arguments:
        attacker: who rolls, with its own dice.
        defense: the first roll's defense, which holds the attack's modifiers and rules.
        roll: the first roll's modifiers.
    """
    die = roll.roll_d20(attacker.dice)
    armor_class = defense.attack.target.stats.armor_class + sum(defense.armor_class_bonuses)
    return defense.attack.rules.hits(die, die + roll.bonus() - armor_class)


@dataclasses.dataclass(frozen=True)
class FumbleConfirmed(base.lib.events.Event):
    """A natural 1 was confirmed as a critical fumble. On the attacker's board, where the result
    (dropping the weapon or focus) will listen.

    Fields:
        fumble: the natural 1 that was confirmed.
    """

    fumble: base.lib.event_kinds.Fumble


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ConfirmsCriticalHits(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A die in the critical range is a critical hit only if a second roll also hits; otherwise
    it's a plain hit. Listens on its owner's board, where the owner's critical hits are said."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.CriticalHit, self.critical_hit)

    def critical_hit(self, event: base.lib.event_kinds.CriticalHit) -> bool:
        """Roll to confirm, and say it isn't a critical hit if that misses. Goes on listening."""
        if not is_confirming_hit(self.owner, event.defense, event.roll):
            event.unconfirmed.append(self)
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ConfirmsFumbles(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A natural 1, which always misses, is a critical fumble only if a second roll misses too.
    Listens on its owner's board, where the owner's natural 1s are said."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.Fumble, self.fumble)

    def fumble(self, event: base.lib.event_kinds.Fumble) -> bool:
        """Roll to confirm, and publish FumbleConfirmed if that misses too. Goes on listening."""
        if not is_confirming_hit(self.owner, event.defense, event.roll):
            self.owner.board.publish(FumbleConfirmed(event))
        return True
