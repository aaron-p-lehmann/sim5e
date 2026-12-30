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

## Rests and lasting spells

- **Watches are 2 hours long, and a long rest is 8 hours**, so a long rest has 4 watches and
  needs 4 characters on watch, whatever the party's size (base: the rest's length shared equally
  among the characters on watch).
- **Any strenuous activity breaks a long rest**, so even a short fight does (book: an hour or more
  of it).
- **A unit keeping a concentration spell up can't start a rest.**
- **Keeping any spell up counts as strenuous activity.**
- After a fight, each caster decides whether to keep its spells going. If it does, an unexpected
  event during the rest can come before or after a spell ends; the Clock keeps them in time order.
