# Echo House: house rules

Where Echo House plays differently from the book. Each rule is set in `echo`'s data files over
`base`'s book rules; the events and data-file design they plug into is in
[events.md](../../../base/docs/design/events.md) and
[data_files.md](../../../base/docs/design/data_files.md). Some Echo House characters have 2024
parts by mistake; those get sorted out later.

## Attacks

- **Ties:** the defender wins. An attack roll that equals the target's armor class misses (book:
  it hits).
- **Critical hits are confirmed.** A die in the critical range is a critical hit only if a second
  attack roll against the same target also hits; otherwise it's a plain hit (book: the die alone
  makes the critical hit).
- **Critical fumbles are on, and confirmed.** A 1 on the die always misses, as in the book; the
  attacker then rolls again, and only a miss on that roll is a fumble. On a fumble the attacker
  drops the weapon or spell focus it attacked with. That's an effect on the attacker that lasts until it picks the item up, which costs a
  bonus action (book: picking an item up is usually the free object interaction). Until then its
  weapon reactions are likely useless. One fumble result for now; a fumble table may come later.
- **Prone:** an attack against a prone unit has advantage when the attacker is within 5 feet or
  the attack is a melee attack, and disadvantage otherwise (book: by distance alone). So a halberd
  from 10 feet gets advantage. Echo House's prone file inherits `base`'s, removes the two distance
  rules, and adds one rule whose test is `any_of` within 5 feet or a melee attack.

## Movement

- **Each speed counts only its own feet.** A unit with more than one speed can move, in a turn,
  as far as its fastest speed, and each speed carries it only as far as that speed's number of
  feet moved by it. With 40 feet of walking and 10 of flying, it can walk 20, fly 10 across a pit
  and walk 10 more. Book (PHB chapter 9, Movement and Position, Using Different Speeds): switching
  to a speed subtracts every foot moved so far from it, so after walking 20 feet that unit can't
  fly at all. "I never want to use that rule." Set by `echo/lib/movement.py`'s `RULES`, the
  Room's `MovementRules` with `speeds_share_feet` off.

## Hit points

- **Full hit points at every level.** Every character and monster gets its hit die's maximum at
  each level: "in my game all characters and monsters get full HP, unless specifically noted
  otherwise on particular creatures" (book: the maximum at first level, then a roll or the
  average). A creature whose file says otherwise keeps what its file says.

## Rests and lasting spells

- **A night watch is 2 hours, a long rest 8 hours, and a short rest 1 hour.** A check for the
  unexpected comes each hour, so a long rest has 4 watches of 2 checks each and needs 4 characters
  on watch, whatever the party's size, and each of them hears two rolls a night (base: the rest
  shared equally among the characters on watch). Joseph: "The lucky dogs."
- **Any strenuous activity breaks a long rest**, so even a short fight does (book: an hour or more
  of it).
- **A unit keeping a concentration spell up can't start a rest.**
- **Keeping any spell up counts as strenuous activity.**
- After a fight, each caster decides whether to keep its spells going. If it does, an unexpected
  event during the rest can come before or after a spell ends; the Clock keeps them in time order.
