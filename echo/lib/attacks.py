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
class Fumble(base.lib.events.Event):
    """An attack's natural 1 was confirmed as a critical fumble. On the attacker's board, where
    the result (dropping the weapon or focus) will listen.

    Fields:
        attack: the attack that fumbled.
    """

    attack: base.lib.event_kinds.Attack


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
    Listens on its owner's board for misses, which the attacker's board hears first."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.Miss, self.miss)

    def miss(self, event: base.lib.event_kinds.Miss) -> bool:
        """On the owner's own natural 1, roll to confirm, and publish Fumble if that misses too.
        Goes on listening."""
        attack = event.attack
        if (
            attack.modifiers.attacker is self.owner
            and attack.die == 1
            and not is_confirming_hit(self.owner, attack.defense, attack.roll)
        ):
            self.owner.board.publish(Fumble(attack))
        return True
