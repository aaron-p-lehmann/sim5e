"""Controllers: what answers a unit's choices (base/docs/design/events.md, section 1). The rules
code asks; the controller answers from its settings, which data files would give it."""

import collections.abc
import dataclasses

import base.lib.event_kinds
import base.lib.events


@dataclasses.dataclass
class ControllerSettings:
    """A controller's answers. A small part of the list in events.md, section 1."""

    use_shield: bool
    use_uncanny_dodge: bool
    go_on_past_nesting_limit: bool


class Controller:
    """The simulator's controller: it answers every choice from its settings, asking nobody."""

    def __init__(self, settings: ControllerSettings) -> None:
        self.settings = settings

    def should_use_shield(
        self, attack: base.lib.event_kinds.Attack, armor_class_bonus: int
    ) -> bool:
        """Whether to cast Shield against this attack: only when its armor class bonus turns the
        hit into a miss."""
        return self.settings.use_shield and not attack.hits_against(
            attack.armor_class + armor_class_bonus
        )

    def should_use_uncanny_dodge(self, modifiers: base.lib.event_kinds.DamageModifiers) -> bool:
        """Whether to halve this attack's damage with Uncanny Dodge."""
        del modifiers  # The prototype's setting is the same for every attack
        return self.settings.use_uncanny_dodge

    def should_go_on_past_nesting_limit(self, event: base.lib.events.Event) -> bool:
        """Whether an event past the nesting limit goes on."""
        del event  # The prototype's setting is the same for every event
        return self.settings.go_on_past_nesting_limit

    def order(
        self,
        event: base.lib.events.Event,
        listenings: list[base.lib.events.Listening],
        initiative: collections.abc.Sequence[base.lib.events.Subscriber],
    ) -> list[base.lib.events.Listening]:
        """The order things that happen at once are settled in, asked of whoever's turn it is:
        rules that need no choice first, then choices in initiative order from that unit's turn.
        initiative starts with that unit."""
        del event  # The prototype's order is the same for every event
        rules = [listening for listening in listenings if not listening.subscription.is_choice]
        choices = [listening for listening in listenings if listening.subscription.is_choice]
        return rules + sorted(choices, key=lambda listening: place(listening, initiative))


def place(
    listening: base.lib.events.Listening,
    initiative: collections.abc.Sequence[base.lib.events.Subscriber],
) -> int:
    """Where the listening's owner comes in initiative; after everyone if it isn't in it."""
    owner = listening.subscription.owner
    if owner in initiative:
        return initiative.index(owner)
    return len(initiative)
