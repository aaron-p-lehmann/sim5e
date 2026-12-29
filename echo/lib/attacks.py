"""Echo House's attack rules (echo/docs/design/house_rules.md, "Attacks"): critical hits and
critical fumbles are both confirmed by a second attack roll."""

import dataclasses
import typing

import base.lib.attacks

if typing.TYPE_CHECKING:
    import base.lib.event_kinds
    import base.lib.unit


@dataclasses.dataclass(frozen=True)
class ConfirmedAttackRules(base.lib.attacks.AttackRules):
    """Attack rules where a die in the critical range is a critical hit only if a second roll
    also hits, and a natural 1, which always misses, is a critical fumble only if a second roll
    misses too. A critical that isn't confirmed is a plain hit, and a 1 that isn't confirmed is a
    plain miss."""

    def is_critical(
        self, attacker: base.lib.unit.Unit, attack: base.lib.event_kinds.Attack
    ) -> bool:
        """True when the die is in the critical range and the confirming roll hits.

        Arguments:
            attacker: who made the attack, and who rolls to confirm it.
            attack: the attack's outcome, a hit, whose adjudication holds the die.
        """
        return self.is_critical_die(attack.adjudication.die) and self.is_confirmed_hit(
            attacker, attack
        )

    def is_fumble(
        self, attacker: base.lib.unit.Unit, attack: base.lib.event_kinds.Attack
    ) -> bool:
        """True when the die is a 1 and the confirming roll misses too.

        Arguments:
            attacker: who made the attack, and who rolls to confirm it.
            attack: the attack's outcome, a miss, whose adjudication holds the die.
        """
        return attack.adjudication.die == 1 and not self.is_confirmed_hit(attacker, attack)

    def is_confirmed_hit(
        self, attacker: base.lib.unit.Unit, attack: base.lib.event_kinds.Attack
    ) -> bool:
        """Make the confirming roll and say whether it hits. Its modifiers are gathered again,
        the attack's and then the defense's, each marked as confirming, and it's settled on the
        same margin as any roll, with no adjudication after the die.

        Arguments:
            attacker: who rolls, with its own dice, and whose board gathers the attack side.
            attack: the attack being confirmed. Its target and to-hit attack are used again.
        """
        first = attack.adjudication.modifiers
        defense = attacker.gather_attack_modifiers(first.target, first.to_hit_attack, self, True)
        roll = defense.attack.roll
        die = attacker.dice.roll_d20(bool(roll.advantage), bool(roll.disadvantage))
        total = die + roll.bonus() + attacker.roll_bonus_dice(roll.bonus_dice)
        armor_class = first.target.stats.armor_class + sum(defense.armor_class_bonuses)
        return self.hits(die, total - armor_class)
