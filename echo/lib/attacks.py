"""Echo House's attack rules (echo/docs/design/house_rules.md, "Attacks"): critical hits and
critical fumbles are both confirmed by a second attack roll. The rules listen to base's attack
events (PotentialHit, Miss), so base needs no hooks of its own for them: each unit in an Echo
House fight gets both subscriptions."""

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
    """Make the confirming roll and say whether it hits: one new d20, with no advantage or
    disadvantage, plus the first roll's bonuses, against the armor class the first roll's
    defense gathered, by the fight's hit margin. It isn't an attack roll, so a 1 or a 20 on it is
    like any other die, and nothing is published for it, so no rule like Lucky or Silvery Barbs
    can change it.

    Arguments:
        attacker: who rolls, with its own dice.
        defense: the first roll's defense, which holds the attack's modifiers and rules.
        roll: the first roll's modifiers, for their bonuses.
    """
    die = attacker.dice.roll(20)
    armor_class = defense.attack.target.stats.armor_class + sum(defense.armor_class_bonuses)
    return die + roll.bonus() - armor_class >= defense.attack.rules.hit_margin


@dataclasses.dataclass(frozen=True)
class FumbleConfirmed(base.lib.events.Event):
    """A natural 1 was confirmed as a critical fumble. On the attacker's board, where the result
    (dropping the weapon or focus) will listen.

    Fields:
        miss: the miss whose natural 1 was confirmed.
    """

    miss: base.lib.event_kinds.Miss


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ConfirmsCriticalHits(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A die in the critical range is a critical hit only if a second roll also hits; otherwise
    it's a plain hit. Listens on its owner's board, where the owner's hits are said first, before
    the target's rules (Silvery Barbs) hear them."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.PotentialHit, self.potential_hit)

    def potential_hit(self, event: base.lib.event_kinds.PotentialHit) -> bool:
        """Roll to confirm the owner's own critical hit, and make it a plain hit if that misses.
        Goes on listening."""
        critical = event.outcome is base.lib.event_kinds.HitOutcome.CRITICAL_HIT
        if (
            event.modifiers.attacker is self.owner
            and critical
            and not is_confirming_hit(self.owner, event.defense, event.roll)
        ):
            event.outcome = base.lib.event_kinds.HitOutcome.HIT
        return True


@dataclasses.dataclass(frozen=True, slots=True, eq=False)
class ConfirmsFumbles(base.lib.events.Subscription[base.lib.unit.Unit]):
    """A natural 1, which always misses, is a critical fumble only if a second roll misses too.
    Listens for Miss on its owner's board, where the owner's misses are said first. Misses
    against the owner are said there too, so it checks who attacked."""

    def start(self) -> None:
        self.listen(self.owner.board, base.lib.event_kinds.Miss, self.miss)

    def miss(self, event: base.lib.event_kinds.Miss) -> bool:
        """When the owner's own attack missed on a natural 1, roll to confirm, and publish
        FumbleConfirmed if that misses too. Goes on listening."""
        missed = event.potential_hit
        if (
            missed.modifiers.attacker is self.owner
            and missed.die == 1
            and not is_confirming_hit(self.owner, missed.defense, missed.roll)
        ):
            self.owner.board.publish(FumbleConfirmed(event))
        return True
