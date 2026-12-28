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

    def __init__(
        self, caster: base.lib.unit.Unit, fight: base.lib.fight.Fight, use_when_hit: bool
    ) -> None:
        """Arguments:
        caster: who knows Shield. Its board carries the attacks against it.
        fight: where the caster is. Its board says when the caster's turn starts, which ends the
            armor class bonus.
        use_when_hit: the caster's data file setting for Shield: whether to cast it when it would
            turn a hit into a miss.
        """
        super().__init__(caster)
        self.caster = caster
        self.fight = fight
        self.use_when_hit = use_when_hit

    def start(self) -> None:
        self.listen(self.caster.board, base.lib.event_kinds.Attack, self.attack)

    def should_cast(self, event: base.lib.event_kinds.Attack) -> bool:
        """Whether to cast Shield against this attack: only when the setting says to and the
        armor class bonus turns the hit into a miss."""
        return self.use_when_hit and not event.hits_against(
            event.armor_class + SHIELD_ARMOR_CLASS_BONUS
        )

    def attack(self, event: base.lib.event_kinds.Attack) -> bool:
        """Cast Shield if the caster is hit, has its reaction, and its setting says to. Goes on
        listening."""
        if (
            event.hits()
            and self.caster.reaction_available
            and self.should_cast(event)
        ):
            self.caster.reaction_available = False
            event.armor_class += SHIELD_ARMOR_CLASS_BONUS
            self.caster.add_subscription(ShieldArmor(self.caster, self.fight))
        return True


class ShieldArmor(base.lib.events.Subscription):
    """Shield's armor class bonus, on attacks against the caster until its next turn starts."""

    def __init__(self, caster: base.lib.unit.Unit, fight: base.lib.fight.Fight) -> None:
        super().__init__(caster)
        self.caster = caster
        self.fight = fight

    def start(self) -> None:
        self.listen(self.caster.board, base.lib.event_kinds.AttackModifiers, self.attack_modifiers)
        self.listen(self.fight.board, base.lib.event_kinds.TurnStart, self.turn_start)

    def attack_modifiers(self, event: base.lib.event_kinds.AttackModifiers) -> bool:
        """Raise the caster's armor class against this attack, and go on listening."""
        event.armor_class += SHIELD_ARMOR_CLASS_BONUS
        return True

    def turn_start(self, event: base.lib.event_kinds.TurnStart) -> bool:
        """End at the start of the caster's turn; until then, go on listening."""
        goes_on = event.unit is not self.caster
        if not goes_on:
            self.stop()
        return goes_on


class UncannyDodge(base.lib.events.Subscription):
    """A rogue's Uncanny Dodge: when an attack hits it, its controller may spend its reaction to
    halve the attack's damage."""

    is_choice = True

    def __init__(self, rogue: base.lib.unit.Unit, use_against_attacks: bool) -> None:
        """Arguments:
        rogue: who has Uncanny Dodge. Its board carries the damage it takes.
        use_against_attacks: the rogue's data file setting for Uncanny Dodge: whether to spend
            its reaction on the first attack each round that hits it.
        """
        super().__init__(rogue)
        self.rogue = rogue
        self.use_against_attacks = use_against_attacks

    def start(self) -> None:
        self.listen(self.rogue.board, base.lib.event_kinds.DamageModifiers, self.damage_modifiers)

    def damage_modifiers(self, event: base.lib.event_kinds.DamageModifiers) -> bool:
        """Halve an attack's damage if the rogue has its reaction and its setting says to. Goes on
        listening."""
        if (
            event.cause == "attack"
            and self.rogue.reaction_available
            and self.use_against_attacks
        ):
            self.rogue.reaction_available = False
            event.changes.whole_hit.append(base.lib.damage.Multiply("Uncanny Dodge", 0.5))
        return True


class Concentration(base.lib.events.Subscription, base.lib.events.Publisher):
    """A caster concentrating on a spell. Taking damage calls for a Constitution saving throw
    (dc 10, or half the damage if that's more); failing it ends the spell."""

    def __init__(self, caster: base.lib.unit.Unit, spell: str) -> None:
        super().__init__(caster)
        self.caster = caster
        self.spell = spell

    def start(self) -> None:
        self.listen(self.caster.board, base.lib.event_kinds.Damage, self.damage)

    def damage(self, event: base.lib.event_kinds.Damage) -> bool:
        """Make the concentration saving throw, and end the spell if it fails. Goes on listening
        while the spell lasts."""
        goes_on = True
        if event.total() > 0:
            saving_throw = self.caster.saving_throw("constitution", max(10, event.total() // 2))
            if saving_throw is not None and not saving_throw.succeeded():
                self.end("failed concentration check")
                goes_on = False
        return goes_on

    def end(self, reason: str) -> None:
        """End the spell: say so on the caster's board, then stop listening."""
        self.publish(
            self.caster.board,
            base.lib.event_kinds.ConcentrationEnd(self.caster, self.spell, reason),
        )
        self.stop()
