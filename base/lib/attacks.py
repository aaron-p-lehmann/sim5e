"""What an attack is made with, and the rules that settle whether it hits. The rules are among the
things tables house rule, so a campaign sets its own (base/docs/design/events.md, section 0)."""

import dataclasses

import base.lib.damage


@dataclasses.dataclass(frozen=True)
class ToHitAttack:
    """An attack that rolls to hit, with a weapon or a spell, as a unit's data file will give it.
    Spells that call for a saving throw instead are another kind."""

    name: str
    melee: bool
    attack_bonus: int
    damage: list[base.lib.damage.DamagePart]


# The lowest die that is a critical hit, by the book. It starts each attack's gathering of its
# critical range, and a rule that widens the range for its owner (Improved Critical) adds a lower
# number there.
CRITICAL_FROM = 20


@dataclasses.dataclass(frozen=True)
class AttackRules:
    """How an attack roll is settled, by the book: a margin of 0 or more hits, a 20 on the die is
    a critical hit and always hits, a 1 always misses, and there are no critical fumbles.

    Simple settings are fields, which a campaign's data file sets (Echo House's defender wins
    ties, so its hit_margin is 1). A rule that needs more than a setting, such as rolling again to
    confirm a critical hit, is a subscription that listens to the attack's events (PotentialHit,
    Fumble, Miss) instead.

    Fields:
        hit_margin: the lowest margin (the attack's total minus the armor class with its
            bonuses) that hits. The book's 0 means a tie hits.
    """

    hit_margin: int

    def hits(self, die: int, margin: int) -> bool:
        """True when an attack with this die hits by this margin: the attack's total minus the
        target's armor class with its bonuses. A 1 always misses and a 20 always hits, whatever
        the margin."""
        if die == 1:
            result = False
        elif die == 20:
            result = True
        else:
            result = margin >= self.hit_margin
        return result
