# Data files: what they hold, their schemas, and how a rule is written

A design to agree on before data-file code is written. It goes with [events.md](events.md), which
says which events the core has; this file says what data files hold and how they're checked. Names
in `backticks` are proposed and can all change.

## 1. What data files hold

- **Rules**: the book rules in `base`, house rules in each campaign's own data files and docs
  ([events.md](events.md), section 0).
- **Creatures**: ability scores, armor class, hit points, speeds, saves, skills, resistances,
  vulnerabilities, immunities, senses; actions (attack bonus, reach or range, damage dice and type,
  save difficulty, area); resources and how they recover; whether it makes death saves; which
  features, spells and controller the unit has.
- **Conditions, features, spells, magic items and monster traits**: each a list of rules in the
  shape below.
- **Controllers**: their settings ([events.md](events.md), section 1). A character's controller
  starts from Character's controller and gets each class's settings through the character's levels,
  then the character's own, then the fight's. The code that reads them comes with the controllers
  themselves, after rooms and motion.
- **Fights**: the room, the units and where they start, anything fixed about the fight.
- **Classes and subclasses**: each in its own data file, built from mixins (section 4), with
  what the class gains at each level.
- **Species**: each, such as Human or Goblin, in its own data file, built from a size and a
  creature type, with what it gains at each level. A monster's kind is a species too: "I really
  want to unify species and creature_type."
- **Abilities**: each in its own data file, built from the kinds of ability it is (section 4), such
  as an opportunity attack being both a melee ability and a reaction.
- **Characters**: each starts from Character, a Creature with levels (Character adds `levels`;
  Creature has none, so a goblin has no levels). Iver's file is "lots of stacks of things to
  describe his class, race, and other things": his species, and the class levels taken, in the order
  they were taken (5e cares which class came first), with the choices made at each. A level means a
  level of a class, and `levels` is a stack with one object for each level taken. Iver, a level 2
  sorcerer, has two sorcerer objects, not one sorcerer object saying 2. Each inherits the sorcerer's
  file and adds his choices at that level (the first: his sorcerous origin, cantrips and spells
  known; the second: one more spell known), and which level of the class it is follows from its
  place in the stack. What every sorcerer gets at a level, like Font of Magic at 2, comes from the
  sorcerer's file. His `species` is a stack the same way, with one Human for each level.
- **Monsters**: a creature with no class levels has the same `species` stack, with one object for
  each hit die, each inheriting a species file: a goblin with 2 hit dice is a Creature with 2 Goblin
  in its species stack, "just like how Iver is a Character with 2 Human in his species stack."
  Goblin is Small, so those are 2d6. "That will keep the same paradigm with monsters that we're
  doing with characters." A monster's own file, such as `default_monsters/goblin.json`, holds the
  stack and the stat block; a nameless goblin is made straight from it, and a named one, or one
  that differs, inherits it.
- **Settings of the core**: how deep events may nest.

The book rules live in `base`; a campaign such as `echo` overrides what it house rules and adds
its own units, fights and rules.

A monster's capabilities and tactics belong in the campaign document (for the table) and in the
data files and code (for the simulation): "monster tactics go in the docs, because they'll be in the
campaign regardless of party composition." The party's tactics belong in the simulation only. A
fight's data file notes only the fight's name and the document it comes from.

## 2. Schemas and classes

- Every data file is checked when it's loaded, raising a clear error that names the file and the
  field, and every problem in it is reported, not just the first. Individual data files get no
  automated tests of their own (STYLE.md).
- A file's schema comes from the abstract files it inherits (section 4): each abstract file names,
  in its `schema` field, the schema files for the fields it adds, such as
  `"schema": ["base/datafiles/schemas/level.json"]`. The schema files are plain JSON Schema, so
  editors and JSON Schema tools understand them. `schema` is a list, so it joins like any other
  list (section 3), and a file's schema is every schema its ancestors name, all of which it must
  meet: a Barbarian file is checked against what Level, the armor mixins and the weapon mixins
  together ask for. A mixin's field types live in its schema file and their defaults in its data
  file, so each fact has one place. JSON Schema's own references are kept for pulling in the small
  shared parts, like a damage roll.
- Every data file becomes its own Python class, "which will almost always be used via their
  superclasses": the Barbarian file's class has as bases the classes of Level, the armor mixins and
  the weapon mixins, so the code asks for a `Level` and gets a Barbarian, or asks whether an
  ability is a `ReactionAbility`. Each class declares the fields its schema adds, so mypy knows
  every field through the mixins, and a class missing a field its mixin declares fails mypy's
  check.
- Every one of these classes is a frozen dataclass, leaves included: "I'd very much prefer
  freezing them." Nothing can change them or add attributes to them. They aren't slotted:
  Python refuses a class with two slotted bases, and multiple inheritance is the point. Slotting
  only the leaves gains nothing, because with unslotted bases the leaves' objects still get a
  `__dict__`, and frozen already refuses new attributes.
- A file's class holds the file's merged values as its defaults. Python's own rules for inherited
  defaults never decide a value: the loader merges the values first, by section 3, and the class
  is built from the merged result.
- An object of a file's class is one thing of that kind: two goblins in a fight are two goblin
  objects. They're the same frozen values, so what tells them apart in a fight is their Unit.
- The Unit is code, not a data file: a slotted class, not frozen, that holds a frozen leaf (a
  goblin, or Iver) as its stats, and everything that changes during a game, such as current and
  temporary hit points, spent reactions and conditions. All the changing fields live
  there, except where it is, which the Room keeps
  ([rooms_motion_and_controllers.md](rooms_motion_and_controllers.md), section 3). Python refuses a changeable dataclass that inherits a frozen one ("cannot inherit
  non-frozen dataclass from a frozen one"), and the reverse, so the Unit holds the leaf rather than
  inheriting it. The event core's Unit already works this way.
- The classes are generated before the linters and mypy run: "If we have the generator generate all
  the classes before the linter and mypy work, they'll be able to check them."
  datamodel-code-generator makes them, run by `tools/generated.py`. Our part is writing, for each
  data file, a schema whose `allOf` names its parents' generated schemas, holding the fields from
  the schema files the file itself names and its merged values as `default`s; the tool turns
  `allOf` into base classes and keeps the defaults. A class is named by its folder, so
  `controllers/creature_controller.json`'s is
  `generated.base.datafiles.controllers.CreatureController`. They're never checked in. Both tox envs build
  them into the git-ignored `generated` folder first: the tests env so the tests can use them, and
  the lint env so strict mypy can check the code that uses them. Each build empties that folder
  first, so nothing runs against old classes, and a `clean` tox env empties it on its own. The
  program builds them as a step of its own before it runs, like compiling, and at start checks that
  they're up to date with the data files and the build (`base/lib/generated.py`), failing with a
  clear message if not. Only the build needs the generator and its template engine, so they're in
  pyproject.toml's `build` dependency group rather than the program's own.
- Every field in a schema is required, and the defaults live in the abstract files that add them,
  all in one place (STYLE.md). A goblin file that leaves out its speed gets it from its Goblin
  species, and a file that inherits from nothing must give everything. Controller choices work the
  same way: the base controller files hold the simulator's answers, and a choice nobody answered
  fails the check on the merged files rather than being asked in the middle of a fight.

## 3. Inheritance

Data files inherit from other files: a goblin boss starts from a goblin, Iver starts from
Character, and Iver's controller from Character's controller. Our own loader does the merging. A
file lists its parents in an `inherits` array, each by its path from the repo's top folder, such
as `base/datafiles/mixins/level.json`, so a campaign's file names base's files the same way base's
own files do. A file can inherit from several files (a "goblin" that is also "undead"). The
loader merges them in the array's order, each over the ones before it, and then the file itself
over all of them. How two values merge depends on what kind of value they are:

1. A plain value (a number, a word, `null`): the later file wins. A goblin that is also undead gets
   type `undead`. `null` counts as a plain value on either side, so a parent's `null` sentinel gives
   way to a child's object or list, and the schema decides where `null` is allowed.
2. A list, including `rules`: the lists are joined in order. The undead goblin keeps Nimble Escape
   and gains Undead Fortitude.
3. An object: merged key by key, with these same rules, unless the later one says
   `"replace": true`. Then it takes the place of the earlier one whole, which is how a file swaps an
   object a parent gave inline for one of its own. Without it, two inline objects that each inherit
   would have their `inherits` lists joined, giving one object two parents. A creature with claws
   replaces the unarmed strike Creature gives every creature:
   `"unarmed_strike": {"inherits": ["base/datafiles/natural_attacks/claw.json"], "replace": true}`.
   "Explicit is better than implicit." `replace` isn't inherited.
4. Taking away something a parent gave: the file says so in a `remove` list. A goblin that lost
   Nimble Escape removes it rather than leaving it out. `remove` has the same shape as the file:
   under a list's key, the names of the items to take away (an item's `name`, or the item itself
   when it's a plain word); under an object's key, what to take away inside it. A file can take
   away only what its own ancestors gave. Removing something none of them gave is an error, since
   it's most likely a misspelling, or a file reaching into a sibling's values.

An object meeting a list, or either meeting a plain value, is an error naming the field: none of
the rules covers it, and it nearly always means one file has the shape wrong.

Each file is merged once, the first time it comes up. Mixins share parents (each armor mixin may
start from the same proficiency file), and with lists joined, a shared file merged twice would
give its lists twice. So the loader lines the files up first (each parent's own ancestors before
it, each file once), then merges along that line: each file takes away what its `remove` names
from what its own ancestors gave, then merges its own values over everything merged so far. In
`inherits: [goblin, undead]`, undead comes after goblin on the line, but undead's `remove` can't
take anything goblin gave, because goblin isn't undead's ancestor.

A `remove` takes away as many copies of a name as the file's own ancestors gave, from the end of
the list. That picks the wrong copy in one case: a diamond, where `f` inherits `a` and `b`, both
inherit `d`, and `a` gives an item with the same name as one of `d`'s. When `b` removes it, the
last copy is `a`'s, not `d`'s. Rather than guess, the loader names it as an error, so the files
get names that don't clash, or we decide then how such a removal should work.

Any object inside a file can inherit too, with its own `inherits` and `remove`, merged by the same
rules. That's how a stack works: each of Iver's levels is an object that inherits the sorcerer's
file and adds his choices at that level, so it becomes an object of the sorcerer's class.

An object like that has no file of its own to name a class after, so it's an object of its
parent's class, and that parent can't be abstract, since nothing can be made of an abstract class
alone. An individual written in a fight's file works the same way: Grik, one goblin in that fight,
inherits the goblin's file, so he's an object of its class, with two Goblin hit dice in his species
stack, and a Strength of his own:

```json
{"inherits": ["base/datafiles/default_monsters/goblin.json"],
 "name": "Grik",
 "ability_scores": {"strength": 12}}
```

No inline object with several parents is expected. If one ever turns up, the generator makes a
class for that list of parents, with each parent's class as a base.

If these rules turn out wrong too often, we revisit them.
The check runs only on the merged result, so a file on its own doesn't have to pass: Iver's file
leaves out what Character gives every character.

## 4. Abstract files and mixins

"I think we need to have some "abstract" datafiles that will always be inherited." An abstract file
says so with `"abstract": true`, which isn't inherited. It's never loaded on its own, only through
the files that inherit it. Its class is abstract too: the generator gives it `abc.ABC` as a base and
an abstract `__init__`, so Python refuses to make one even with every value given ("Can't
instantiate abstract class") and mypy flags any code that tries. Each file that inherits it gets
its own `__init__` from the dataclass decorator, so it can be made. A field the abstract file gives
no value for also has no default in its class. `tox -e lint` checks every data file, the linters'
rule applied to data files: an abstract file against its schema for the values it gives, without
requiring the fields it leaves to its children, and every other file in full. Every file,
abstract or not, becomes a class that mypy checks: "I think you should create classes from all of
the data files and lint all of them."

"We lean hard into multiple inheritance." A part of a class, species or ability becomes a mixin of
its own when it holds several things, when it's likely to be selected for later, or when it has
special rules. Anything else is written directly in the file that has it: "There are a lot of
characteristics of barbarians that don't include multiple things, are not shared by other
classes, and aren't likely to be selected for, so they will be listed directly in the datafile."
The mixins so far, each a file of its own:

- **Creatures**: Creature(Proficiencies, Traits) (what every creature's file has, such as its
  species stack) and Character(Creature) (adds the stack of levels and the proficiency bonus by
  character level). A monster needs no mixin of its own: it's a Creature whose hit dice come from
  its species stack. "Unit" is kept for the object in a fight that holds a creature (section 2).
- **Traits**: speeds, senses, resistances, vulnerabilities, immunities and languages, which a
  creature has of its own and gets from its species, so both inherit it.
- **Levels**: Level(Proficiencies), with the class levels that give an ability score improvement.
- **Hit dice**: no mixin. Each holds one number, so Level has a `hit_die` field that each class file
  sets, and each size has a `monster_hit_die`. A Creature works out its hit dice: with any class
  levels, one die per level, of that level's class; with none, one die per species entry, of the
  `monster_hit_die` of that entry's size. By the book a character gets the die's maximum at
  first level, then a roll or the die's average at each level after. A campaign can set every level
  to the maximum. If a rule ever picks classes by their hit die, hit-dice mixins can come back.
- **Spell slots**: FullCaster (the wizard's and bard's slots by level), HalfCaster (the paladin's
  and ranger's).
- **Proficiencies**: Proficiencies (lists of armor, weapons, skills and saving throws, which
  Creature and Level inherit), and LightArmor, MediumArmor, HeavyArmor, Shields, SimpleWeapons and
  MartialWeapons, each inheriting it with the list of what it makes the unit proficient in.
- **Classes and subclasses**: for example Barbarian(Level, LightArmor, MediumArmor, Shields,
  SimpleWeapons, MartialWeapons), with `hit_die` 12, and Berserker(Barbarian). Each has
  `abilities_by_level`, a dictionary from a level to the array of abilities gained at it.
- **Sizes and creature types**: Medium and the other sizes; Humanoid and the other creature types.
  A species gives its own speeds, since species of one type differ (a dwarf walks 25 feet, a
  wood elf 35).
- **Species**: Species(Traits), and for example Human(Species, Humanoid, Medium) and
  Goblin(Species, Humanoid, Small), with `abilities_by_level` like a class.
- **Abilities**: Ability (with `improvements_by_level`, when and how the ability improves),
  ReactionAbility, AttackAbility, MeleeAttack(AttackAbility), RangedAttack(AttackAbility). For
  example, AttackOfOpportunity(MeleeAttack, ReactionAbility).

JSON object keys are always text, so a level dictionary's keys are `"1"` to `"20"`, and the schema
lets no other key in.

A character's file is then mostly stacks: Iver(Character) lists his species and his levels, each
an object inheriting its file.

### Fields of the mixins

What each mixin adds. Each field is required, and its default lives in the mixin that adds it
(section 2). The schema files in `base/datafiles/schemas/` hold their types.

- **Creature**: `name`; `species` (the stack: one species object for each class level, or for each
  hit die of a creature with no class levels); `ability_scores` (the six); `armor_class`;
  `unarmed_strike` (the book's, which a creature with claws replaces); `abilities` (what this one
  creature has that its species and classes don't give it); `makes_death_saves` (false, so monsters
  die at 0 hit points; Character makes it true); `controller` (the creature controller, which
  Character replaces with the character controller). By the book a monster's hit points are its
  dice's average; a campaign can set them to the maximum.
- **Character**: `levels` (the stack of level objects, in the order taken) and
  `proficiency_bonus_by_level`, by character level.
- **Traits**: `speeds` (walking, flying, swimming, climbing, burrowing, in feet); `senses`;
  `resistances`, `vulnerabilities`, `immunities`, `condition_immunities`; `languages`.
- **Proficiencies**: `armor_proficiencies`, `weapon_proficiencies`, `skill_proficiencies` and
  `saving_throw_proficiencies`, each a list. Lists join, so a Barbarian's list is everything its
  mixins give. Each armor and weapon will be a data file of its own (its armor class or damage, its
  properties), which these lists name.
- **Level**: `class_name`; `hit_die`; `choices` (what was chosen at this level);
  `abilities_by_level`; `ability_score_improvement_levels`, a list. Lists join, so base gives 4, 8,
  12, 16 and 19, and a fighter's file adds 6 and 14; `skill_choices` (how many skills the class's
  first level picks, and from which list), which each class gives; `controller_settings` (the
  controller settings the class changes, laid over the character's controller as
  [events.md](events.md) section 1 says).
- **FullCaster and HalfCaster**: `spell_slots_by_level` (the slots of each spell level, by class
  level) and `caster_level_share` (1 for full casters, one half for half casters), which is how
  multiclassing adds up spell slots. The class file gives its own `spellcasting_ability`.
- **Classes**: `saving_throw_proficiencies` (the two the class gives at first level),
  `skill_choices` and `abilities_by_level`.
- **Subclasses**: nothing of their own beyond the class's fields. A subclass inherits its class, and
  `abilities_by_level` merges level by level with its lists joined, so Berserker's level 3 holds
  the barbarian's level 3 abilities and Frenzy. A level that picks the subclass inherits the
  subclass's file, and it still counts as a barbarian level, because Berserker is a Barbarian.
- **Sizes**: `size`, `space_feet` (how many feet across the unit takes up) and `monster_hit_die`
  (Tiny 4, Small 6, Medium 8, Large 10, Huge 12, Gargantuan 20).
- **Creature types**: `creature_type`.
- **Species**: `ability_score_bonuses_by_level` and `abilities_by_level`, with its traits through
  Traits.
- **Ability**: `name`, `improvements_by_level`, `uses` (how many, and whether they come back on a
  short rest, a long rest or not at all) and `rules` (section 5). ReactionAbility adds `spends`
  (the reaction). AttackAbility adds `attack_ability_score` (an ability score, or `spellcasting`)
  and `damage` (a list of damage parts). MeleeAttack adds `reach_feet`. RangedAttack adds
  `normal_range_feet` and `long_range_feet`.

## 5. How a rule is written

A rule has a required `name` and three parts, named so it reads like a sentence: `when` (which
event), `if` (a list of tests that must all be true) and `then` (a list of outcomes). The name is
how a `remove` list finds the rule (section 3), and what the event log shows for it. Each test and
outcome is a small named piece with its own settings, and each name matches one small class in the
code. "self" means the unit the rule is attached to. A rule about an attack always names both roles,
`attacker` and `target`, each `self`, `ally`, `enemy` or `anyone`, and both are required. Anything
that carries rules (a feature, a condition, a spell) keeps them in a `rules` array, even when
there's only one, so the code always reads the same shape. A sketch, not a final format:

```json
{
  "name": "Pack Tactics",
  "rules": [
    {"name": "pack tactics",
     "when": "attack_modifiers",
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
    {"name": "attacked from within 5 feet",
     "when": "attack_modifiers",
     "if": [{"attacker": "anyone", "target": "self"}, {"distance_at_most": 5}],
     "then": [{"give": "advantage"}]},
    {"name": "attacked from farther than 5 feet",
     "when": "attack_modifiers",
     "if": [{"attacker": "anyone", "target": "self"}, {"distance_more_than": 5}],
     "then": [{"give": "disadvantage"}]},
    {"name": "attacking",
     "when": "attack_modifiers",
     "if": [{"attacker": "self", "target": "anyone"}],
     "then": [{"give": "disadvantage"}]}
  ]
}
```

Prone goes by distance, not by melee or ranged: a halberd from 10 feet has disadvantage, and an
Eldritch Blast from 5 feet gets advantage from prone and disadvantage from the separate rule on
ranged attacks next to an enemy, so it's a straight roll.

That's the book's rule, in base. A campaign can house rule it: its prone file inherits base's
prone, takes out the two distance rules by name with a `remove` list, and adds its own:

```json
{
  "inherits": ["base/datafiles/conditions/prone.json"],
  "remove": {"rules": ["attacked from within 5 feet", "attacked from farther than 5 feet"]},
  "rules": [
    {"name": "attacked from within 5 feet or in melee", "when": "attack_modifiers", "...": "..."}
  ]
}
```

Its "within 5 feet or in melee" uses `any_of`, a test of its own holding a list of tests, true when
any of them is.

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

## 6. Rules that need code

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

## 7. Open questions

None right now.
