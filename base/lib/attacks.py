"""What an attack is made with, and the rules that settle whether it hits. The rules are among the
things tables house rule, so a campaign sets its own (base/docs/design/events.md, section 0)."""

import dataclasses
import typing

import base.lib.damage

if typing.TYPE_CHECKING:
    import base.lib.event_kinds
    import base.lib.unit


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
    """How an attack roll is settled, by the book: a margin of 0 or more hits, a 20 on the die is
    a critical hit and always hits, a 1 always misses, and there are no critical fumbles.

    Simple settings are fields, which a campaign's data file sets (Echo House's defender wins
    ties, so its hit_margin is 1). A rule that needs more than a setting, such as rolling again to
    confirm a critical hit, goes in a subclass that overrides is_critical or is_fumble.

    Fields:
        hit_margin: the lowest margin (the attack's total minus the armor class with its
            bonuses) that hits. The book's 0 means a tie hits.
        critical_from: the lowest die that is a critical hit, 20 in the book. A feature that
            widens the range (Improved Critical) lowers it.
        natural_one_misses: whether a 1 on the die misses whatever the margin, as in the book.
    """

    hit_margin: int
    critical_from: int
    natural_one_misses: bool

    def is_critical_die(self, die: int) -> bool:
        """True when the die is in the critical range, which always hits."""
        return die >= self.critical_from

    def is_critical(  # pylint: disable=unused-argument
        self, attacker: base.lib.unit.Unit, attack: base.lib.event_kinds.Attack
    ) -> bool:
        """True when a hit is a critical hit. By the book, the die alone decides.

        Arguments:
            attacker: who made the attack. The book doesn't need it; a subclass can use it to
                roll again and publish, as a confirmation roll does.
            attack: the attack's outcome, a hit, whose adjudication holds the die.
        """
        return self.is_critical_die(attack.adjudication.die)

    def is_fumble(  # pylint: disable=unused-argument
        self, attacker: base.lib.unit.Unit, attack: base.lib.event_kinds.Attack
    ) -> bool:
        """True when a miss is a critical fumble. The book has none, so never.

        Arguments:
            attacker: who made the attack, for a subclass that rolls again to confirm.
            attack: the attack's outcome, a miss, whose adjudication holds the die.
        """
        return False

    def hits(self, die: int, margin: int) -> bool:
        """True when an attack with this die hits by this margin: the attack's total minus the
        target's armor class with its bonuses."""
        if die == 1 and self.natural_one_misses:
            result = False
        elif self.is_critical_die(die):
            result = True
        else:
            result = margin >= self.hit_margin
        return result
