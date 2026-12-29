# Echo House: house rules

Where Echo House plays differently from the book. Each rule is set in `echo`'s data files over
`base`'s book rules; the events and data-file design they plug into is in
[events.md](../../../base/docs/design/events.md) and
[data_files.md](../../../base/docs/design/data_files.md). Some Echo House characters have 2024
parts by mistake; those get sorted out later.

## Attacks

- **Ties:** the defender wins. An attack roll that equals the target's armor class misses (book:
  it hits).
- **Critical fumbles are on.** On a fumble the attacker drops the weapon or spell focus it attacked
  with. That's an effect on the attacker that lasts until it picks the item up, which costs a
  bonus action (book: picking an item up is usually the free object interaction). Until then its
  weapon reactions are likely useless. One fumble result for now; a fumble table may come later.
- **Prone:** an attack against a prone unit has advantage when the attacker is within 5 feet or
  the attack is a melee attack, and disadvantage otherwise (book: by distance alone). So a halberd
  from 10 feet gets advantage. Echo House's prone file inherits `base`'s, removes the two distance
  rules, and adds one rule whose test is `any_of` within 5 feet or a melee attack.

## Hit points

- **Full hit points at every level.** Every character and monster gets its hit die's maximum at
  each level: "in my game all characters and monsters get full HP, unless specifically noted
  otherwise on particular creatures" (book: the maximum at first level, then a roll or the
  average). A creature whose file says otherwise keeps what its file says.

## Rests and lasting spells

- **Any strenuous activity breaks a long rest**, so even a short fight does (book: an hour or more
  of it).
- **A unit keeping a concentration spell up can't start a rest.**
- **Keeping any spell up counts as strenuous activity.**
- After a fight, each caster decides whether to keep its spells going. If it does, an unexpected
  event during the rest can come before or after a spell ends; the Clock keeps them in time order.
