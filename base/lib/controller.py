"""Controllers: what answers a unit's choices (base/docs/design/events.md, section 1). The rules
code asks; the controller answers. Choices that belong to one spell or feature, like when to cast
Shield, are settings of that spell's or feature's own subscription, so the prototype's controller
answers only the order of things that happen at once."""

import collections.abc
import dataclasses

import base.lib.events


@dataclasses.dataclass(slots=True, eq=False)
class Controller:
    """The simulator's controller: it answers every choice itself, asking nobody."""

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
