# Data files: what they hold, their schemas, and how a rule is written

A design to agree on before data-file code is written. It goes with [events.md](events.md), which
says which events the core has; this file says what data files hold and how they're checked. Names
in `backticks` are proposed and can all change.

## 1. What data files hold

- **Rules**: the book rules in `base`, house rules in each campaign's own data files and docs
  ([events.md](events.md), section 0).
- **Units**: ability scores, armor class, hit points, speeds, saves, skills, resistances,
  vulnerabilities, immunities, senses; actions (attack bonus, reach or range, damage dice and type,
  save difficulty, area); resources and how they recover; whether it makes death saves; which
  features, spells and controller the unit has.
- **Conditions, features, spells, magic items and monster traits**: each a list of rules in the
  shape below.
- **Controllers**: their settings ([events.md](events.md), section 1). A character's controller
  starts from Character's controller and gets each class's settings through the character's levels,
  then the character's own, then the fight's.
- **Fights**: the room, the units and where they start, anything fixed about the fight.
- **Classes**: each class in its own data file, defined level by level.
- **Characters**: each starts from Character, a Unit with levels (the Character schema adds
  `levels`; Unit has none, so a goblin has no levels), and lists its race and the class levels
  taken, in the order they were taken (5e cares which class came first), with the choices made at
  each. Its classes are data it lists, not files it inherits from. A level means a level of a class,
  and `levels` is a stack with one object for each level taken. Iver, a level 2 sorcerer, has two
  sorcerer objects, not one sorcerer object saying 2. Each names the class and his choices at that
  level (the first: his sorcerous origin, cantrips and spells known; the second: one more spell
  known), and which level of the class it is follows from its place in the stack. What every
  sorcerer gets at a level, like Font of Magic at 2, comes from the sorcerer's class file.
- **Settings of the core**: how deep events may nest.

The book rules live in `base`; a campaign such as `echo` overrides what it house rules and adds
its own units, fights and rules.

A monster's capabilities and tactics belong in the campaign document (for the table) and in the
data files and code (for the simulation): "monster tactics go in the docs, because they'll be in the
campaign regardless of party composition." The party's tactics belong in the simulation only. A
fight's data file notes only the fight's name and the document it comes from.

## 2. Schemas

- Every kind of data file has a schema, a JSON Schema file in `datafiles/schemas`, and every file
  is checked against its schema when it's loaded, raising a clear error that names the file and
  the field. Individual data files get no automated tests of their own (STYLE.md).
- Schemas come at a finer grain than whole files: each part that shows up in more than one place
  (a level, a rule, a damage roll) has a schema of its own, and the file schemas build from them
  with JSON Schema references.
- The schemas are turned into Python dataclasses with datamodel-code-generator, so the code reads
  a data file as typed objects rather than dictionaries. Each part's schema becomes its own
  dataclass, such as a `Level`. They're built when the program starts, after the schema trees
  are merged, and never checked in. Both tox envs build the same dataclasses into a git-ignored
  folder first: the tests env so the tests can use them, and the lint env so strict mypy can check
  the code that uses them. Every build empties that folder first, so nothing runs against old
  classes. A `clean` tox env empties it on its own; one small step in `tools/` does the emptying,
  and `clean`, `tests` and `lint` all run it.
- Every field in a schema is required, and the defaults live in the base data files, all in one
  place (STYLE.md). A goblin file that leaves out its speed gets it from base's unit file, and a
  file that inherits from nothing must give everything. Controller choices work the same way: the
  base controller files hold the simulator's answers, and a choice nobody answered fails the check
  on the merged files rather than being asked in the middle of a fight.

## 3. Inheritance

Both schemas and data files can inherit from other files: a goblin boss starts from a goblin, Iver
starts from Character, and Iver's controller from Character's controller. Our own loader does the
merging, for both. A schema can be a merged tree too, listing parents in its own `inherits` array,
and it's put together before any data file is checked against it. JSON Schema's own references are
kept for pulling in the small shared parts, like a `Level`. A data file is merged before the schema
check, so the check sees the whole file. A data file can inherit from several files, listed in an
`inherits` array (a "goblin" that is also "undead"). The loader merges them in the array's order,
each over the ones before it, and then the file itself over all of them. How two values merge
depends on what kind of value they are:

1. A plain value (a number, a word): the later file wins. A goblin that is also undead gets type
   `undead`.
2. A list, including `rules`: the lists are joined in order. The undead goblin keeps Nimble Escape
   and gains Undead Fortitude.
3. An object: merged key by key, with these same rules.
4. Taking away something a parent gave: the file says so in a `remove` list. A goblin that lost
   Nimble Escape removes it rather than leaving it out.

If these rules turn out wrong too often, we revisit them.
The check runs only on the merged result, so a file on its own doesn't have to pass: Iver's file
leaves out what Character gives every character.

## 4. How a rule is written

A rule is written in three parts, named so it reads like a sentence: `when` (which event), `if` (a
list of tests that must all be true) and `then` (a list of outcomes). Each test and outcome is a
small named piece with its own settings, and each name matches one small class in the code. "self"
means the unit the rule is attached to. A rule about an attack always names both roles, `attacker`
and `target`, each `self`, `ally`, `enemy` or `anyone`, and both are required. Anything that carries
rules (a feature, a condition, a spell) keeps them in a `rules` array, even when there's only one,
so the code always reads the same shape. A sketch, not a final format:

```json
{
  "name": "Pack Tactics",
  "rules": [
    {"when": "attack_modifiers",
     "if": [
       {"attacker": "self", "target": "anyone"},
       {"ally_within": {"feet": 5, "of": "target", "able_to_act": true}}
     ],
     "then": [{"give": "advantage"}]}
  ]
}
```

This reads "when an attack's modifiers are gathered, if I'm the attacker and an ally who can act is
within 5 feet of the target, then give advantage". A condition has several rules:

```json
{
  "name": "prone",
  "rules": [
    {"when": "attack_modifiers",
     "if": [{"attacker": "anyone", "target": "self"}, {"distance_at_most": 5}],
     "then": [{"give": "advantage"}]},
    {"when": "attack_modifiers",
     "if": [{"attacker": "anyone", "target": "self"}, {"distance_more_than": 5}],
     "then": [{"give": "disadvantage"}]},
    {"when": "attack_modifiers",
     "if": [{"attacker": "self", "target": "anyone"}],
     "then": [{"give": "disadvantage"}]}
  ]
}
```

Prone goes by distance, not by melee or ranged: a halberd from 10 feet has disadvantage, and an
Eldritch Blast from 5 feet gets advantage from prone and disadvantage from the separate rule on
ranged attacks next to an enemy, so it's a straight roll.

That's the book's rule, in base. A campaign can house rule it: its prone file inherits base's
prone, takes out rules with a `remove` list, and adds its own. "Either of these" is a test of its
own, `any_of`, holding a list of tests.

A spell adds how long it lasts and how it ends:

```json
{
  "name": "Hold Person",
  "concentration": true,
  "lasts": {"rounds": 10},
  "start": {"saving_throw": "wisdom", "dc": "caster_spell_dc"},
  "gives": ["paralyzed"],
  "ends": [{"when": "turn_end", "whose": "target", "saving_throw": "wisdom"}]
}
```

A choice, such as a reaction, adds `"asks": "controller"` and what it spends, `"spends":
"reaction"`. The opportunity attack itself can be a rule like this in `base`.

## 5. Rules that need code

When a rule can't be said with the data-file pieces, a data file can name a Subscription subclass
registered under a name (never by an import path). Such an entry must also have a `reason` field,
required by the schema, saying why the data-file pieces can't say it. That field is where the
reason lives; documents are generated from it, so they can't fall out of date. This is the
exception, kept so by three habits:

1. Custom code only when the data-file pieces can't say it. The pull request that adds it points
   to the `reason` field in a judgment-call comment.
2. Two custom rules with the same shape become a data-file piece, and both become data.
3. A list of every custom rule and its `reason`, generated by a tool in `tools/` rather than
   written by hand.

## 6. Open questions

None right now.
