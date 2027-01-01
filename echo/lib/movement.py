"""Echo House's movement rules (echo/docs/design/house_rules.md, "Movement"): each speed counts
only the feet moved by it, in place of the book's rule that switching speeds subtracts every foot
moved so far. An Echo House fight's Room takes these rules."""

import base.lib.movement

RULES = base.lib.movement.MovementRules(speeds_share_feet=False)
