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


@dataclasses.dataclass(frozen=True)
class AttackRules:
    """How an attack roll is settled. The book: ties hit, a 20 on the die is a critical hit and
    always hits, a 1 always misses, and there are no critical fumbles."""

    ties_hit: bool
    critical_from: int
    natural_one_misses: bool
    critical_fumbles: bool

    def is_critical(self, die: int) -> bool:
        """True when the die alone makes the attack a critical hit."""
        return die >= self.critical_from

    def is_fumble(self, die: int) -> bool:
        """True when the die makes the attack a critical fumble."""
        return self.critical_fumbles and die == 1

    def hits(self, die: int, margin: int) -> bool:
        """True when an attack with this die hits by this margin: the attack's total minus the
        target's armor class with its bonuses. A margin of 0 is a tie."""
        if die == 1 and self.natural_one_misses:
            result = False
        elif self.is_critical(die):
            result = True
        elif margin == 0:
            result = self.ties_hit
        else:
            result = margin > 0
        return result
