# Events: how the core is used, which events it needs, and what data files can set

A design to agree on before any of the events core is written. Nothing here is code yet. Names in
`backticks` are proposed names for events and data-file fields; they can all change.

## 0. Ground rules

- **Names**: English words, except the abbreviations the 5e books themselves use as names, `dc`,
  `ac` and `hp`. Prose here spells them out.
- **Rules set**: the 2014 rules, as in the 2014 System Reference Document 5.1. Some of the Echo
  House characters have 2024 parts by mistake; those get sorted out later. Rule examples here are
  described in my own words, not quoted.
- **House rules are data**: anything tables commonly house rule (how a tie on an attack roll goes,
  what a natural 20 or a natural 1 does, critical fumbles) is set in data files. `base` holds the
  book rules and a campaign overrides them. Echo House: defenders win ties, and critical fumbles
  are on.
- **The code applies rules; every choice the rules leave open goes to a controller, and every
  controller's answers come from data files.** Things the 5e text fixes, like resistance applying
  after other damage modifiers, stay in code. What data files hold, and how, is in
  [data_files.md](data_files.md).
- **Anything that changes over time goes through events**, inside fights or not (a rest, a spell
  running out). Building a character and levelling up are plain methods, since nothing needs to
  react to them.

## 1. Who uses the core

sim5e has three uses, and they share the same objects:

1. **Character creator and maintainer.** Builds a character from data files (race, class levels,
   choices, items) and keeps it between sessions: rests, spent hit dice and spell slots, damage
   taken outside a fight.
2. **Encounter manager.** Helps the person running a game at the table. Each Unit keeps its own hit
   points, conditions and concentration, an effect ends through its own subscription to turn
   events, and the rules' reminders ("Iver must make a Constitution save to keep concentration")
   come out as questions to that unit's controller. The encounter manager isn't an object in the
   core: it's a screen that sets up a Fight and lets a person be the controller for some units.
3. **Fight simulator.** Runs whole fights many times, unattended.

The rules code (attacks, saves, damage, reactions) never picks a target or rolls a die itself. It
asks two replaceable objects:

- **Controller**: answers choices for a unit. Which action to take on its turn, which target,
  whether to spend its reaction on a Shield spell, which order to settle things that happen at
  once. In the simulator it's a behaviour controller configured from data files; in the encounter
  manager it asks the person; in tests it gives scripted answers.
- **Dice**: rolls dice. Seeded random dice in the simulator, entered by the person in the encounter
  manager, scripted in tests.

So a simulated fight runs start to finish with nobody asked anything, and a unit test can give a
rule exact rolls and exact choices, checking the rule rather than a win rate.

### What a controller's data files set

A controller's data files layer the way a character's levels do. Iver's controller starts from
Character's controller; each class's controller settings (sorcerer, then a subclass's if there is
one) come in through his levels, merged in level order; then his own file, then anything one fight
changes. A fight
that needs tactics of its own gets a controller subclass (in `echo` for Echo House fights) that the
fight's data file names. Every choice a controller can be asked is a field in its schema, and
the merged files must fill every one, so a missing setting fails the schema check when the files
load, never in the middle of a fight ([data_files.md](data_files.md)). What we expect to
configure, to be made exact later:

- **Targets**: ordered preferences (nearest, lowest hit points, a concentrating caster, whoever hit
  me last), and who to leave alone.
- **Actions**: preferences with conditions ("Fireball if at least 3 enemies would be in it"), and
  what to save resources for.
- **Position**: the distance it likes to keep, staying near allies, whether it risks opportunity
  attacks.
- **Reactions**: when to use each (Shield only if it turns a hit into a miss).
- **Thresholds**: when to heal, retreat or give up.
- **Concentration**: when to drop one spell for another.
- **Order**: the order to settle things that happen at once (section 2).
- **What it knows**: whether it can see things a player at the table couldn't, like an enemy's
  exact hit points.
- **Mistakes**: how often it takes a choice other than its best one.

## 2. How events work

### Publishers, subscribers and boards

- **Something publishes when it is doing something.**
  - The **Fight** publishes when the rules or the simulator are doing something: turn order, a new
    unit joining.
  - The **Room** publishes when the environment is doing something: a burning building, a falling
    tree, a storm blowing someone across it. It doesn't publish a unit's own movement, but it does
    settle which squares a proposed path or area actually covers, since it knows the walls, holes
    and pit traps.
  - A **Unit** publishes what it does: walking, attacking, casting, and the damage it deals.
  - An **effect** publishes what it does: Spirit Guardians dealing damage at the start of a turn,
    Wall of Fire burning someone who passes through it.
  - The **Clock** publishes time passing, in fights and between them. Some things last or recover
    in hours and days, and time passing is when the unexpected finds the party.
- Something with a position that moves, like Spiritual Weapon, Flaming Sphere or a summoned
  creature, is a Unit, even one nobody can target.
- It's pure pub/sub: **subscribers pick the kinds of event they want**, and publishers publish
  without knowing who listens.
- Events go on **boards**, and a subscriber picks a board as well as a kind of event:
  - An event about one unit only goes on **that unit's board**: its damage and healing, its saves,
    effects starting and ending on it, resources it spends.
  - An event that involves more than one unit or a place goes on **the fight's board**: `move` and
    `step`, `attack_modifiers` and `attack`, a spell cast, turns.
  - What the environment does goes on **the room's board**: the fire spreading, the tree falling.
  - A unit's own rests go on its own board. Time passing goes on **the clock's board**, which
    lasts from one fight to the next.
- Anyone may subscribe to another unit's board. Warding Bond makes its caster take damage whenever
  the warded creature does, so it subscribes to the warded creature's board. The fight subscribes
  to each unit's `drop_to_zero` and `death` when the unit joins, to decide who wins, and an event
  log subscribes to every board.

### Effects

An effect is anything that sits on a unit or in the room for a while: a condition, a spell's
effect, a feature that has been switched on (Rage), a death saving throw. It's a **Subscription
subclass**, with a method for each event it listens for. Joseph's death save subscription is the
model: it listens for the start of the unit's turn, damage and healing.

A lasting spell is an effect that both subscribes and publishes. Wall of Fire subscribes to `step`
to see who passes through it, and publishes the damage it deals. A concentration spell's effect
publishes `concentration_end` when its caster fails a concentration check or ends the spell.

An effect has a source (who caused it) and ends itself through its own subscriptions: after a
number of rounds, at the start or end of someone's next turn, when its source's concentration
ends, on a successful save, or when something removes it.

### Pairs of events

Most things a unit does come as a pair of events:

1. The **first** gathers every modifier. It doesn't roll and it doesn't decide success. For dice it
   is named `..._modifiers` (`attack_modifiers`, `damage_modifiers`, `saving_throw_modifiers`,
   `ability_check_modifiers`). Things with no dice name it `..._attempt` (`move_attempt`,
   `spell_cast_attempt`), so rules can step in before they happen: an opportunity attack before
   the mover leaves reach, Counterspell stopping a spell.
2. The **second** does the thing: rolls the dice where there are any, decides the result, and
   applies it (`attack`, `damage`, `saving_throw`, `ability_check`, `move`, `spell_cast`).

Where rules can change a roll after seeing it (Shield, Lucky, Bardic Inspiration, Cutting Words),
the second event has one moment after the die is rolled and before the result is final.

### Order, nesting

- **Order inside one event**: the 5e rule is that whoever controls the creature whose turn it is
  picks the order of things that happen at once. So the core asks that unit's controller, and its
  data files answer. The base files give the simulator's default: rules that need no choice
  first, then reactions in initiative order starting with whose turn it is. Two examples:
  - Heavy Armor Master (3 off) and Uncanny Dodge (halve) on 20 damage: 20 − 3 = 17, halved = 8;
    or halved = 10, − 3 = 7.
  - An orc walks away from a rogue and a fighter, offering two opportunity attacks. Whoever goes
    first may drop the orc, and the other keeps their reaction.
- **A response can publish new events**, which finish before the outer event goes on (an
  opportunity attack is a whole attack in the middle of a move). After them, the outer event checks
  it still makes sense (a mover killed by the opportunity attack doesn't finish moving).
- **Reactions** are a unit's choice, made by its controller; using one spends the unit's reaction.
- **Nesting depth** is a data-file setting. Past it, every further bounce asks the controller of
  the unit it would affect whether to go on, so two units who Warding Bond each other can bounce
  damage as long as their controllers keep saying yes.

## 3. The events

Each event lists what it carries, then examples of rules that respond to it.

### Fight flow (published by the Fight)

- `fight_start`: the units, the room, the initiative order. Lair setup; units that are surprised.
- `round_start`: the round number. Lair actions take their own place in the order, at count 20.
- `turn_start`: whose turn. The unit gets its reaction back; recharge rolls (Recharge 5–6);
  regeneration; death saving throws at 0 hit points; damage for starting a turn in an area
  (Spirit Guardians); effects that last "until the start of your next turn" end (Dodge).
- `turn_end`: whose turn. Saves to end an effect (Hold Person); effects that last "until the end of
  your next turn" end; legendary actions of other units.
- `round_end`: the round number.
- `fight_end`: which side won, or why it stopped. Each caster's controller then decides, for each
  of its lasting spells, whether to keep it going; the ones it doesn't keep end.
- `unit_join`: a unit added to the fight (a summoned creature, reinforcements).

### Movement (published by whatever is moving)

Movement is on 5-foot squares.

- `move_attempt` and `move`: a whole movement: the mover, where from, where to, the path, and
  whether the mover chose to move (forced movement and teleporting don't provoke opportunity
  attacks). Attempt: the Room settles the squares the path actually covers (a wall stops it) and
  puts the settled path back on the event, so the mover sees the change when the attempt is done;
  its controller then decides whether to take the new path, pick another or stop, before `move` goes
  out. Only what the mover could know changes the path up front; a hidden pit trap acts on `step`,
  when the mover reaches it. For rules about the movement as a whole: Booming Blade's "moves
  willingly", anything that cares where a move ends.
- `step_attempt` and `step`: each square along the path. For rules about squares: speed 0 stops it
  (grappled), difficult terrain doubles the cost, opportunity attacks when leaving reach, Spike
  Growth for each 5 feet, an area's edge (Spirit Guardians, Moonbeam). Areas track "the first time
  on a turn" themselves, so there are no separate area events.

Theatre of the mind could later skip `step` and use `move` alone, without anything built for it
now. But every rule that subscribes to `step` (Wall of Fire, opportunity attacks, Spike Growth, an
area's edge) does nothing without steps, so theatre of the mind would need its own versions of
those rules, or a Room that publishes a `step` each time a move crosses something that matters
("passes through the wall", "leaves the orc's reach").

### Attacks

- `attack_modifiers`: attacker, target, the attack used (melee or ranged, weapon or spell),
  distance. Gathers the attack's modifiers (ability, proficiency, a magic weapon) and the target's
  armor class modifiers. Advantage and disadvantage (prone, blinded, invisible, Pack Tactics, a
  ranged attack with an enemy next to you, long range); cover.
- `attack`: rolls the d20, keeping the die itself as well as the total. Then the moment for rules
  that change the roll: Shield (cast "when you are hit", it counts against the triggering attack,
  so it can turn the hit into a miss), Lucky, Bardic Inspiration, Cutting Words. Then the hit test
  from the rules data files (book: meeting armor class hits, a natural 20 always hits and is a
  critical hit, a natural 1 always misses; Echo House: defenders win ties, critical fumbles). On a
  hit: riders (grapple, a poison save), Stunning Strike, Sentinel, Divine Smite and Sneak Attack
  (added to the damage). On a miss: Riposte. On an Echo House critical fumble: the attacker drops
  the weapon or spell focus it attacked with. That's an effect on the attacker which lasts until
  it picks the item up, which costs a bonus action at that table (a data-file setting; in the book
  picking an item up is usually the free object interaction). Until then its weapon reactions are
  likely useless.
- `damage_modifiers`: source, target, what caused it (an attack, a failed or successful save),
  critical hit. Gathers, for each damage type, its dice and its flat amount kept apart (a critical
  hit doubles dice, not flat bonuses; a flame tongue is slashing 1d8 + 3, fire 2d6), plus a short
  list of whole-hit modifiers (Uncanny Dodge, half damage on a successful save). Per-type
  modifiers: Heavy Armor Master on nonmagical bludgeoning, piercing and slashing.
- `damage`: rolls each type's dice, adds its flat amount, applies the per-type modifiers, then the
  whole-hit ones, then resistance, vulnerability and immunity per type (fixed order, in code),
  then temporary hit points, then hit points. Responses: concentration save, Hellish Rebuke (a
  reaction), regeneration stopped by fire or acid.

### Hit points, dying and death (each unit's board)

- `drop_to_zero_attempt` and `drop_to_zero`: the unit, the damage left over. Attempt: Relentless
  Endurance or Undead Fortitude keep it at 1 hit point; damage left over at least its maximum kills
  it outright. Doing: a monster dies, by default; a unit whose data file says it makes death saves
  falls unconscious and starts dying.
- `death`: the unit and the cause. Its concentration ends; the fight checks whether a side is down.
- `healing_modifiers` and `healing`: the amount. Bonus healing (Disciple of Life). Doing: a dying
  unit wakes up and its death saves reset.
- `temporary_hp`: the amount. Temporary hit points don't add up; the unit keeps the
  higher.

### Saves and ability checks (each unit's board)

- `saving_throw_modifiers` and `saving_throw`: the unit, the ability (or a death save), the
  difficulty, the source. Modifiers: advantage (Magic Resistance against spells), bonuses (Bless,
  Aura of Protection), automatic failure (Strength and Dexterity saves while paralyzed or stunned).
  After the roll: Legendary Resistance, Indomitable. Then what the save was for happens.
- `ability_check_modifiers` and `ability_check`: the unit, the ability and skill, the difficulty or
  the opposing check. Grappling and shoving contests; initiative is a Dexterity check. Jack of All
  Trades, Reliable Talent.

### Spells and concentration

- `spell_cast_attempt` and `spell_cast`: the caster, the spell, the slot level, targets or area.
  Attempt: Counterspell; missing components (Silence); the Room settles which squares an area
  actually covers (a wall blocks a cone or a line, though Fireball spreads around corners).
  Doing: concentration starts; Mage Slayer.
- `concentration_end`: published by the spell's effect. The caster, the spell, why it ended (failed
  check, the caster ending it, a new concentration spell, incapacitated, dead). Every effect of that
  spell ends.

### Effects, resources and rests (each unit's board)

- `effect_start_attempt` and `effect_start`: the unit, the effect, its source, how long it lasts.
  Attempt: immunity to a condition stops it. Doing: the effect starts listening.
- `effect_end`: the unit, the effect, why. Effects that depend on it end too.
- `resource_spend_attempt` and `resource_spend`: the unit, the resource (action, bonus action,
  reaction, movement, spell slot, a feature's uses, hit dice), the amount. Attempt: refused if the
  unit hasn't enough (nothing goes below zero); Action Surge adds an action.
- `short_rest` and `long_rest`: published for each unit on its own board, since in 5e every
  creature rests on its own (spends its own hit dice; one can finish a long rest while another is
  interrupted). Resources recover; hit dice are spent on a short rest. Resting is an effect on the
  unit (see Time).

### Time (published by the Clock, on the clock's board)

- `time_passes`: how long, and the time now. In a fight the clock moves 6 seconds for each round, so
  there's one source of time across fights. Between fights the Clock keeps a list of what's due and
  when: watches, dawn, and each effect with a duration, which tells the Clock when it ends (Mage
  Armor's 8 hours). When the app moves time on ("travel to town", "until sundown"), the Clock jumps
  from one due time to the next, so things happen in time order and nothing hears about time unless
  something of its own is due: if a spell runs out at minute 40 and something turns up at minute 50,
  the spell has ended first. Character actions slot in between. Effects that last rounds still count
  turns.
- `dawn`: the day's new start, at a time set in data files. Uses that come back "at dawn" (many
  magic items) recover.
- Resting is an effect on the unit, started by `effect_start` like any other. When a group rests,
  the app asks each unit to rest and tells it whether it's on watch; there's no Party object. The
  effect counts `time_passes` until the rest is long enough (book: 1 hour short, 8 hours long),
  watches for what interrupts it (book, for a long rest: an hour or more of walking, fighting,
  casting spells or the like; Echo House: any strenuous activity at all, so even a short fight
  breaks it, a unit keeping a concentration spell up can't start a rest, and keeping any spell up
  counts as strenuous activity), and then publishes `short_rest` or `long_rest`. Both the lengths
  and what interrupts a rest are data-file settings, since tables house rule them.
- `watch`: the start of a watch, and its length. Watches run all the time, day and night, and are
  always on the Clock's list; what changes is who listens. During a rest, the rest is split into
  equal watches, one for each character taking a watch, so a watch is the rest's length divided by
  that count; the count comes from a data file or is set when the party rests. Outside a rest, a
  watch is a short rest's length, set in data files. Each Unit knows whether it's on watch, so the
  event names no one. The Room the party is in rolls on the table of unexpected events for its area,
  which its data file names (rooms in one area can share a table). A unit with its own chance of
  turning up, such as one hunting the party, rolls that chance. The units on watch keep watch.
  During the day the listener may be only the DM, through the app's controller.
- `unexpected_event`: published by the Room or unit that decided something happens, with what it is
  and where: in a dungeon, a monster stumbling on the party; in town, a pickpocket or a vendor who
  won't let go. The units on watch pick it up (and may spot it in time); a fight can start, which
  can interrupt a rest.

## 4. What lives in code

Everything else lives in data files. [data_files.md](data_files.md) says what they hold and how
a rule is written in one.

- The event core: publishers, subscribers, subscriptions, boards, order, nesting.
- The order of steps inside each action (attack, damage, movement, the turn), and the parts of
  each step the 5e text fixes, like resistance coming last.
- The room's geometry, kept in the Room: squares, distance, reach, areas, line of sight, cover.
  Plain questions (how far, can it see) are methods on the Room; settling a proposed path or area
  is the Room answering an `..._attempt` event.
- The pieces data files can use: each `if` test and each `then` outcome is a small class
  registered under its name. `base` registers the 5e ones; a campaign such as `echo` can register
  more.
- Controllers: how a kind of unit decides, reading its settings, with subclasses for fights that
  need their own tactics.
- Rules the data-file pieces can't say: a Subscription subclass registered under a name, which a
  data file names. This is the exception; [data_files.md](data_files.md) says how it's kept rare.

### Tests this makes possible

- **Unit tests**: each `if` test and `then` outcome; each condition or feature, by publishing one
  event to a tiny fight with scripted dice and controller.
- **Component tests**: an action's steps together (an attack against a unit with Shield and
  Uncanny Dodge).
- **End-to-end tests**: a few whole fights.

## 5. Next steps

Ideas Joseph agreed with, for after this design:

1. **An event log.** One subscriber on every board records each event. It gives a readable
   transcript of any fight, lets tests check that events happened in a given order rather than
   compare win rates, and gives the encounter manager an undo (replay the log up to a point).
2. **A speed check early.** Thousands of simulated fights, each publishing a pair of events for
   every step and every roll, could be slow in plain Python. A small timing test before the data
   files are built around the design tells us whether steps need to be coarser.
3. **A throwaway prototype.** A small prototype on its own branch, never merged: one attack with
   Shield, Uncanny Dodge and a concentration save, through the pairs as designed. It shows whether
   the pairs, delivery and order hold up, and gives the timing for step 2.
4. **Grow the data-file pieces from real rules.** Writing the 15 conditions in the rule shape
   first shows which `if` tests and `then` outcomes are really needed before any are coded.

## 6. Open questions

None right now. [data_files.md](data_files.md) has its own.
