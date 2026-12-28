"""Controllers: what answers a unit's choices (base/docs/design/events.md, section 1). The rules
code asks; the controller answers from its settings, which data files would give it."""

import collections.abc
import dataclasses

import base.lib.event_kinds
import base.lib.events


@dataclasses.dataclass(frozen=True)
class ControllerSettings:
    """A controller's answers. A small part of the list in events.md, section 1."""

    use_shield: bool
    use_uncanny_dodge: bool
    go_on_past_nesting_limit: bool


class Controller(base.lib.events.NestingDecider):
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

    def should_use_uncanny_dodge(  # pylint: disable=unused-argument
        self, modifiers: base.lib.event_kinds.DamageModifiers
    ) -> bool:
        """Whether to halve this attack's damage with Uncanny Dodge."""
        return self.settings.use_uncanny_dodge

    def should_go_on_past_nesting_limit(  # pylint: disable=unused-argument
        self, event: base.lib.events.Event
    ) -> bool:
        """Whether an event past the nesting limit goes on."""
        return self.settings.go_on_past_nesting_limit

    def order(  # pylint: disable=unused-argument
        self,
        event: base.lib.events.Event,
        listenings: list[base.lib.events.Listening],
        initiative: collections.abc.Sequence[base.lib.events.Subscriber],
    ) -> list[base.lib.events.Listening]:
        """The order things that happen at once are settled in, asked of whoever's turn it is:
        rules that need no choice first, then choices in initiative order from that unit's turn.

        Arguments:
            event: what is happening. The board asks for an order each time it delivers an event,
                so a controller could order differently by kind of event; this one orders every
                event the same way.
            listenings: every listening that will hear the event, in the order they started
                listening. The result holds the same listenings, reordered.
            initiative: the fight's units in initiative order, starting with the unit whose turn
                it is, so a choice's place in the result is its owner's place in this sequence.
                A choice whose owner isn't in it goes last.
        """
        rules = [listening for listening in listenings if not listening.subscription.is_choice]
        choices = [listening for listening in listenings if listening.subscription.is_choice]
        return rules + sorted(choices, key=lambda listening: place(listening, initiative))


def place(
    listening: base.lib.events.Listening,
    initiative: collections.abc.Sequence[base.lib.events.Subscriber],
) -> int:
    """Where the listening's owner comes in initiative; after everyone if it isn't in it."""
    try:
        position = initiative.index(listening.subscription.owner)
    except ValueError:
        position = len(initiative)
    return position
