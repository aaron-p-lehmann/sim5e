"""Test-only stand-ins for reaction options and a concentration spell, named for what they do,
until data files give units real ones. The effects tests use them, and so does the timing tool
(tools/time_events.py)."""

import dataclasses

import base.lib.damage
import base.lib.effects
import base.lib.event_kinds
import base.lib.unit

# How much RaisesArmorClassAsReaction raises its owner's armor class, as Shield does
ARMOR_CLASS_RAISE = 5


@dataclasses.dataclass(frozen=True, slots=True)
class RaisesArmorClassAsReaction(base.lib.effects.ReactionOption):
    """An option like Shield, for the one attack it's used on: when an attack against its owner
    would hit, and raising the owner's armor class by 5 would make it miss, it does so with the
    reaction."""

    def offer(self, reaction: base.lib.effects.Reaction) -> None:
        reaction.offer(
            reaction.owner.board,
            base.lib.event_kinds.AttackAdjudication,
            self.attack_adjudication,
        )

    def attack_adjudication(
        self, owner: base.lib.unit.Unit, event: base.lib.event_kinds.AttackAdjudication
    ) -> bool:
        """Raise the armor class if the attack is against the owner, hits as things stand, and
        would miss with the raise. Returns whether the reaction was used."""
        raised_margin = event.margin() - ARMOR_CLASS_RAISE
        used = (
            event.modifiers.target is owner
            and event.is_hit()
            and raised_margin < event.modifiers.rules.hit_margin
        )
        if used:
            event.armor_class_bonuses.append(ARMOR_CLASS_RAISE)
        return used


@dataclasses.dataclass(frozen=True, slots=True)
class HalvesAttackAsReaction(base.lib.effects.ReactionOption):
    """An option like Uncanny Dodge: it halves an attack's damage to its owner with the reaction.

    Fields:
        should_use: whether to use it, as an option's data-file setting would say.
    """

    should_use: bool

    def offer(self, reaction: base.lib.effects.Reaction) -> None:
        reaction.offer(
            reaction.owner.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers
        )

    def damage_modifiers(
        self, owner: base.lib.unit.Unit, event: base.lib.event_kinds.DamageModifiers
    ) -> bool:
        """Halve an attack's damage to the owner if should_use says to. Returns whether the
        reaction was used."""
        used = (
            isinstance(event.cause, base.lib.event_kinds.PotentialHit)
            and event.target is owner
            and self.should_use
        )
        if used:
            event.whole_hit_changes.append(base.lib.damage.Multiply("halved", 0.5))
        return used


class HoldsConcentration(base.lib.effects.Concentration):
    """A concentration spell with nothing of its own, so a test sees concentration alone."""

    spell = "holds concentration"

    def start_spell(self) -> None:
        """Nothing to listen for beyond what ends it."""
