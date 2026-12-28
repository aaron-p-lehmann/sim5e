"""The effects the prototype tries out: Shield, Uncanny Dodge and concentration. Each is a
Subscription subclass with a method for each event it listens for (base/docs/design/events.md,
section 2, "Effects"). In sim5e proper they'd be data-file rules; here they're code, to try out
the core."""

import base.lib.damage
import base.lib.event_kinds
import base.lib.events
import base.lib.fight
import base.lib.unit

SHIELD_ARMOR_CLASS_BONUS = 5


class ShieldReaction(base.lib.events.Subscription):
    """A caster who knows Shield: when an attack would hit it, its controller may spend its
    reaction to raise its armor class until the start of its next turn, this attack included."""

    is_choice = True

    def __init__(self, caster: base.lib.unit.Unit, fight: base.lib.fight.Fight) -> None:
        super().__init__(caster)
        self.caster = caster
        self.fight = fight

    def start(self) -> None:
        self.listen(self.fight.board, base.lib.event_kinds.Attack, self.attack)

    def attack(self, event: base.lib.event_kinds.Attack) -> None:
        """Cast Shield if the caster is hit, has its reaction, and its controller says to."""
        if event.target is not self.caster or not event.hits():
            return
        if not self.caster.reaction_available:
            return
        if not self.caster.controller.should_use_shield(event, SHIELD_ARMOR_CLASS_BONUS):
            return
        self.caster.reaction_available = False
        event.armor_class += SHIELD_ARMOR_CLASS_BONUS
        self.caster.add_subscription(ShieldArmor(self.caster, self.fight))


class ShieldArmor(base.lib.events.Subscription):
    """Shield's armor class bonus, on attacks against the caster until its next turn starts."""

    def __init__(self, caster: base.lib.unit.Unit, fight: base.lib.fight.Fight) -> None:
        super().__init__(caster)
        self.caster = caster
        self.fight = fight

    def start(self) -> None:
        self.listen(self.fight.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
        self.listen(self.fight.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> None:
        """Raise the caster's armor class against this attack."""
        if event.target is self.caster:
            event.armor_class += SHIELD_ARMOR_CLASS_BONUS

    def turn_start(self, event: base.lib.event_kinds.TurnStart) -> None:
        """End at the start of the caster's turn."""
        if event.unit is self.caster:
            self.stop()


class UncannyDodge(base.lib.events.Subscription):
    """A rogue's Uncanny Dodge: when an attack hits it, its controller may spend its reaction to
    halve the attack's damage."""

    is_choice = True

    def __init__(self, rogue: base.lib.unit.Unit) -> None:
        super().__init__(rogue)
        self.rogue = rogue

    def start(self) -> None:
        self.listen(self.rogue.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> None:
        """Halve an attack's damage if the rogue has its reaction and its controller says to."""
        if event.cause != "attack" or not self.rogue.reaction_available:
            return
        if not self.rogue.controller.should_use_uncanny_dodge(event):
            return
        self.rogue.reaction_available = False
        event.changes.whole_hit.append(base.lib.damage.Multiply("Uncanny Dodge", 0.5))


class Concentration(base.lib.events.Subscription, base.lib.events.Publisher):
    """A caster concentrating on a spell. Taking damage calls for a Constitution saving throw
    (dc 10, or half the damage if that's more); failing it ends the spell."""

    def __init__(self, caster: base.lib.unit.Unit, spell: str) -> None:
        super().__init__(caster)
        self.caster = caster
        self.spell = spell

    def start(self) -> None:
        self.listen(self.caster.board, base.lib.event_kinds.Damage, self.damage)

    def damage(self, event: base.lib.event_kinds.Damage) -> None:
        """Make the concentration saving throw, and end the spell if it fails."""
        if event.total() == 0:
            return
        saving_throw = self.caster.saving_throw("constitution", max(10, event.total() // 2))
        if saving_throw is not None and not saving_throw.succeeded():
            self.end("failed concentration check")

    def end(self, reason: str) -> None:
        """End the spell: say so on the caster's board, then stop listening."""
        self.publish(
            self.caster.board,
            base.lib.event_kinds.ConcentrationEnd(self.caster, self.spell, reason),
        )
        self.stop()
