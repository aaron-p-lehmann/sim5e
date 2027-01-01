# Events: how the core is used, which events it needs, and what data files can set

The design of the event core and the events it carries. The core itself is in `base/lib`
(events.py, event_kinds.py, effects.py and the modules they use), built from the prototype in
PR 4 and Joseph's answers in its review. Names in `backticks` are names for events and data-file
fields; those the code doesn't have yet can still change. Each event's class is the name in
CamelCase: `attack_adjudication` is `AttackAdjudication`.

## 0. Ground rules

- **Names**: English words, except the abbreviations the 5e books themselves use as names, `dc`,
  `ac` and `hp`. Prose here spells them out.
- **Rules set**: the 2014 rules, as in the 2014 System Reference Document 5.1. A campaign's own docs
  say where its characters differ. Rule examples here are described in my own words, not quoted.
- **House rules are data**: anything tables commonly house rule (how a tie on an attack roll goes,
  what a natural 20 or a natural 1 does, critical fumbles) is set in data files. `base` holds the
  book rules and a campaign overrides them in its own data files and its own docs.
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
  which order to settle things that happen at once. A choice that belongs to one spell or
  feature, like whether to cast Shield, is a setting of that spell's or feature's own
  subscription, from the unit's data file, not a method on the controller: "its smelly to have
  special methods for every spell hanging off of the caster class, on the chance that a
  particular caster learns and uses that spell." In the simulator it's a behaviour controller configured from data files; in the encounter
  manager it asks the person; in tests it gives scripted answers.
- **Dice**: rolls dice. Seeded random dice in the simulator, entered by the person in the encounter
  manager, scripted in tests.

So a simulated fight runs start to finish with nobody asked anything, and a unit test can give a
rule exact rolls and exact choices, checking the rule rather than a win rate.

### What a controller's data files set

A controller's data files layer the way a character's levels do. Iver's controller starts from
Character's controller; each class's controller settings (sorcerer, then a subclass's if there is
one) come in through his levels; then his own file, then anything one fight changes. Each class is
laid over once, the class with the fewest levels first, so the one with the most goes last and
wins; on a tie, the class with the most recent level goes last. A plain setting is the last one
given. A class's target preferences go in front of what's there, so the earlier ones become
tie-breaks; each preference narrows the enemies to those it picks out, and one that picks out
nobody is skipped: `["concentrating", "lowest_hit_points"]` is the weakest concentrating caster,
or the weakest enemy if nobody is concentrating. A fight that needs tactics of its own gets a controller subclass (in the campaign's own
folder) that the fight's data file names. Every choice a controller can be asked is a field in its
schema, and the merged files must fill every one, so a missing setting fails the schema check when
the files load, never in the middle of a fight ([data_files.md](data_files.md)). What we expect to
configure, to be made exact later:

- **Targets**: ordered preferences (nearest, lowest hit points, a concentrating caster, whoever hit
  me last), and who to leave alone.
- **Actions**: preferences with conditions ("Fireball if at least 3 enemies would be in it"), and
  what to save resources for.
- **Position**: the distance it likes to keep, staying near allies, whether it risks opportunity
  attacks.
- **Thresholds**: when to heal, retreat or give up.
- **Concentration**: when to drop one spell for another.
- **Order**: the order to settle things that happen at once (section 2).
- **What it knows**: whether it can see things a player at the table couldn't, like an enemy's
  exact hit points.
- **Mistakes**: how often it takes a choice other than its best one.

## 2. How events work

### Who publishes, subscribers and boards

- **Something publishes when it is doing something**, by publishing an event on a board. There's
  no publisher class or role: whatever is doing something calls the board's `publish`.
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
- It's pure pub/sub: **subscribers pick the kinds of event they want**, and whatever publishes
  does so without knowing who listens.
- Events go on **boards**, and a subscriber picks a board as well as a kind of event:
  - Each unit has one board for its own events: its turns starting, its damage and healing, its
    saves, effects starting and ending on it, resources it spends, and the events of attacks it
    makes and attacks made on it. An attack's events go where the rules that change them listen:
    its modifiers on the attacker's board, where the attacker's own rules (Bless) add to it, and
    its defense's on the target's (Dodge, prone, cover); its adjudication on the attacker's board and then the
    target's, so a die the attacker adds is in before the target's rules (Shield) decide; its
    outcome and the damage on the target's board; a critical hit and a natural 1 on the
    attacker's board; a miss on the attacker's board and then the target's.
  - An event about the fight itself, involving more than one unit, goes on **the fight's board**: a
    spell cast, a unit joining, the fight and its rounds starting and ending.
  - An event about the place goes on **the room's board**: `entering_cube` and `move`, and what
    the environment does, like the fire spreading or the tree falling. "The room is the place, the
    fight is the event, the units are the participants." Rules that care where any unit goes (Wall
    of Fire) listen once, on the room's board. `leaving_cube` goes on the mover's own board and on
    the boards of the units threatening the cubes it's leaving, the way an attack goes on its
    target's board, so only those units' opportunity attacks and Sentinel hear it.
  - A unit's own rests go on its own board. Time passing goes on **the clock's board**, which
    lasts from one fight to the next.
- Anyone may subscribe to another unit's board. Warding Bond makes its caster take damage whenever
  the warded creature does, so it subscribes to the warded creature's board. Pack Tactics listens
  on every ally's board, since "the allies' event queues are where the bonuses to attack go". The
  fight subscribes to each unit's `drop_to_zero` and `death` when the unit joins, to decide who
  wins.
- Every board is made by the **core**, which keeps them all by id. An id is made when the program
  runs, never written in code: the board's kind, its name and a count, like `unit:goblin-2`, so
  two goblins' boards never share one and a run's log reads the same each time it's repeated.
  Removing a board, as when its unit leaves the encounter, stops every listening on it.

### Delivery

- A subscription **listens** for one kind of event on one board, with one of its methods as the
  handler. It hears only that exact kind, not its subclasses.
- While a listening's handler runs, the listening is out of that board's deliveries, so it doesn't
  hear what its own handling publishes there. The handler returns whether to go on listening: a
  one-shot rule returns False. Other listenings on the same board do hear an event published
  while the board is still delivering an earlier one.
- A listening started while its board is delivering waits until the board's last delivery under
  way ends, then joins it. A listening stopped mid-delivery doesn't hear the event.
- There's **no nesting limit**. A listening never hears an event while its own handler runs, and
  new listenings wait, so a chain of events can't come back round to a listening already in it.
  Two units can't bounce damage between them with Warding Bond either, since casting it again
  ends the first bond. The core counts how deep events are nested now, for the event log.

### The event log

The core tells a **recorder** of everything that happens on its boards: each publication, each
listening that starts or stops, and each time one hears an event, each with its board and how
deep events were nested. The event log is the recorder that keeps them, in order; the log listens
to nothing. Its entry for a publication holds a copy of the event as it was published, and each
hearing's entry a copy as that listener left it, since rules go on gathering into the event's
lists, so the log shows the gathering step by step. A core with no log has a recorder that notes
nothing.

### Effects

An effect is anything that sits on a unit or in the room for a while: a condition, a spell's
effect, a feature that has been switched on (Rage), a death saving throw. It's a **Subscription
subclass**, with a method for each event it listens for. Joseph's death save subscription is the
model: it listens for the start of the unit's turn, damage and healing. Every subscription is a
frozen dataclass, and keeps track of the boards it listens on, so it can stop on all of them at
once.

A unit's **reaction** is one subscription, holding the options the unit could use it on (Shield,
Uncanny Dodge, an opportunity attack), each listening for what could provoke it. When an option
is used, the reaction stops every option's listening, so no other option can spend a second
reaction, and puts them back when its owner's turn starts. Each option decides for itself whether
to act, from its own data-file setting: "When it is fired, it determines whether it wants to act
and how."

A lasting spell is an effect that both subscribes and publishes. Wall of Fire subscribes to `entering_cube`
to see who passes through it, and publishes the damage it deals. A concentration spell's effect
publishes `concentration_start` on its caster's board when it starts, which ends any other spell
the caster was concentrating on, and `concentration_end` when its caster fails a concentration
check or ends the spell. Every concentration spell builds on one base class, which listens for
what ends concentration and then starts the spell's own listenings; ending it stops them all, on
every board.

An effect has a source (who caused it) and ends itself through its own subscriptions: after a
number of rounds, at the start or end of someone's next turn, when its source's concentration
ends, on a successful save, or when something removes it.

### Which events change

A publisher reads what rules decided from the event itself once the publication is over, since
publishing returns nothing. So an event that carries one result rules can set is a slotted,
changeable dataclass, and rules set it directly (Silvery Barbs sets the `potential_hit`'s
reroll). This replaces the earlier rule that no event changes once made, which assumed
publication could return a result: "Its silly adding unnecessary lists to events so that we have
a place for an immutable object to carry data." An event that gathers several rules'
contributions carries lists they add to (a bonus die, an armor class bonus, a damage change), and
the next event is built from what was gathered. An event that only says what happened is frozen.

### Pairs of events, and three for a d20

Most things a unit does come as a pair of events:

1. The **first** gathers every modifier. It doesn't roll and it doesn't decide success. For dice it
   is named `..._modifiers` (`attack_modifiers`, `damage_modifiers`, `saving_throw_modifiers`,
   `ability_check_modifiers`). Things with no dice name it `..._attempt` (`spell_cast_attempt`),
   so rules can step in before they happen: Counterspell stopping a spell. Movement has its own
   two moments for each cube, `leaving_cube` and `entering_cube` (see Movement).
2. The **second** does the thing: rolls the dice where there are any, decides the result, and
   applies it (`potential_hit`, `damage`, `saving_throw`, `ability_check`, `move`,
   `spell_cast`).

A d20 roll has two more events between them, since rules can change the dice before one is
chosen, and act after seeing the die but before the outcome is settled. So a d20 roll goes:

1. `..._modifiers`, before the die: the bonus, advantage and disadvantage, and dice rolled with
   it (Bless's d4, 2014 Inspiration's advantage).
2. `attack_check_or_save`, the dice as they came up, which rules can change before the roller
   chooses one (Lucky).
3. `..._adjudication`, after the die: dice added once it's seen (Bardic Inspiration, Cutting
   Words), and Shield's armor class, since it's cast "when you are hit". An attack's die of 1 or
   in the critical range skips it.
4. The outcome (`potential_hit` or `miss`, `saving_throw`). A rule that turns a failed saving
   throw into a success (Legendary Resistance) sets the outcome's success; one that makes an
   attack roll again (Silvery Barbs) sets the `potential_hit`'s reroll.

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
- **Reactions** are choices: the order puts every rule that needs no choice first, then the
  choices. The split is made in one place in the core, and every order uses it. Outside a fight,
  where there's no initiative, the order is rules, then choices, each in the order they started
  listening; order matters little there.

## 3. The events

Each event lists what it carries, then examples of rules that respond to it.

### Fight flow (published by the Fight)

A unit's turns starting and ending go on that unit's own board; the rest go on the fight's board.

- `fight_start`: the units, the room, the initiative order. Lair setup; units that are surprised.
- `round_start`: the round number. Lair actions take their own place in the order, at count 20.
- `turn_start`: whose turn. The unit's reaction puts its options back; recharge rolls (Recharge 5–6);
  regeneration; death saving throws at 0 hit points; damage for starting a turn in an area
  (Spirit Guardians); effects that last "until the start of your next turn" end (Dodge).
- `turn_end`: whose turn. Saves to end an effect (Hold Person); effects that last "until the end of
  your next turn" end; legendary actions of other units.
- `round_end`: the round number.
- `fight_end`: which side won, or why it stopped. Each caster's controller then decides, for each
  of its lasting spells, whether to keep it going; the ones it doesn't keep end.
- `unit_join`: a unit added to the fight (a summoned creature, reinforcements).

### Movement (published by whatever is moving)

Movement is through 5-foot cubes, with height; the whole design is in
[rooms_motion_and_controllers.md](rooms_motion_and_controllers.md). There's no `move_attempt`: the
path comes from the Room's own search, and the Room checks each cube can be entered, and what it
costs, in its own code.

- `leaving_cube`: each cube along the path, before the mover leaves it, and whether the mover
  chose to move (forced movement doesn't provoke opportunity attacks). For rules that act while the
  mover is still there: opportunity attacks ("right before the creature leaves your reach"), speed
  0 stopping it (grappled, Sentinel).
- `entering_cube`: each cube along the path, once the mover is in it, and whether the mover chose
  to move. For rules about where the mover now is: a hidden pit or trap, Spike Growth for each 5
  feet, an area's edge (Spirit Guardians, Moonbeam), Wall of Fire, and rules that care whether it
  moved by choice (Booming Blade's "willingly moves"). Areas track "the first time on a turn"
  themselves, so there are no separate area events.
- `move`: after the last cube, the cubes walked and whether the mover chose to move. For rules
  about where a move ended; the Room works out threatened cubes again here.
- `fall`: a unit with nothing under it, and the height it falls. It's the cause of the falling
  damage, so feather fall and Slow Fall change that damage in `damage_modifiers`.

Theatre of the mind could later skip the cube events and use `move` alone, without anything built
for it now. But every rule that listens to the cube events does nothing without them, so theatre
of the mind would need its own versions of those rules, or a Room that publishes them each time a
move crosses something that matters ("passes through the wall", "leaves the orc's reach").

### Attacks

- `attack_modifiers`: attacker, target, the to-hit attack used (melee or ranged, weapon or
  spell), the attack rules, and the roll's modifiers being gathered. On the attacker's board.
  Gathers the attack side before the die: the attack's bonus (ability, proficiency, a magic
  weapon), the attacker's advantage and disadvantage (Pack Tactics, a ranged attack with an enemy
  next to you, long range), dice rolled with the d20 (Bless), and the critical range: it starts
  at the book's 20, and a rule that widens it (Improved Critical, for weapon attacks) lowers it
  to its own number only if that's lower, so ranges don't stack.
- `defense_modifiers`: the attack's modifiers, and the armor class bonuses being gathered. On the
  target's board, right after `attack_modifiers`, since advantage decides how many d20s are
  rolled. Gathers the defense side before the die: armor class bonuses (cover) and advantage or
  disadvantage that comes from the target (Dodge, prone, invisible).
- `attack_check_or_save`: the d20s have been rolled, before anything is settled from them. It
  carries who rolls, what for (an attack roll, an ability check or a saving throw), the roll's
  fixed modifiers, and the dice, which rules change in place. For an attack it's published twice:
  on the attacker's board with every die rolled, so the attacker's rules (Lucky) can change them
  before the attacker chooses one by advantage and disadvantage; then on the target's board with
  the one die chosen, so the target's rules (Lucky, against an attack) can change it, and the
  lowest value there is the die. A rule tells its owner's own rolls from attacks against its
  owner by who rolls. A saving throw is published once, on the roller's board.
- The die then settles the outcome, in this order: a 1 misses, and a die in the critical range is
  a critical hit, both with no adjudication, since nothing there can undo a hit or miss by the
  die; any other die is adjudicated.
- `attack_adjudication`: the die and the total are being worked out against the armor class. On
  the attacker's board, then the target's. Dice added after seeing the die (Bardic Inspiration,
  Precision Attack); armor class bonuses (Shield, cast "when you are hit", counts against this
  attack, so it can turn the hit into a miss); Cutting Words; Sentinel's reaction to an attack on
  someone else. A rule on the target's side checks that its owner is the target, since the
  attacker's board hears this too. The attack rules settle the margin: everything on the attack
  side (the die, the bonus, dice added) minus everything on the defense side (armor class and its
  bonuses); the book's margin of 0 or more hits, and a campaign changes it in its data files.
- `potential_hit`: the attack hit, critically or not, before its damage. It carries the
  modifiers, the defense, the roll's fixed modifiers, the die and the outcome. On the attacker's
  board, then the target's, so the attacker's rules (a campaign's confirming roll, a vorpal
  sword) act before the target's (Silvery Barbs, adamantine armor) see what they did. A rule that
  makes a critical hit a plain one (adamantine armor, a confirming roll that misses) changes its
  outcome to a hit. A rule that makes the attacker roll again and use the lower die (Silvery
  Barbs) sets its reroll: the attacker rolls one d20 and publishes it with
  the first die as an `attack_check_or_save` on its own board, takes the lower, and publishes
  that on the target's, so Lucky gets the same two chances (an attacker's Lucky can choose its
  own die over both, as with disadvantage, per Sage Advice); then it settles a new
  `potential_hit` from that die with the same modifiers, and publishes that, so another reroll can follow. Savage Attacks
  and Brutal Critical will listen here too. Then the attacker deals the damage, which carries the
  `potential_hit` as its cause. There's no `hit` event beyond it. Rules the attacker adds once a
  hit is confirmed (Sneak Attack, Divine Smite) put their dice straight into the damage, in the
  attacker's code, with no listening. Riders (grapple, a poison save) and Stunning Strike follow
  the damage.
- `fumble`: the die came up 1. On the attacker's board, before the `miss`. By the book nothing
  more happens; a campaign with critical fumbles listens here.
- `miss`: the outcome, a miss. On the attacker's board, then the target's, so the attacker's
  rules and the target's (Riposte) both hear it, each checking whose side its owner is on.
- Simple attack rules are settings in the rules data files: the lowest margin that hits. The
  critical range belongs to the attacker, not the table, so it's gathered with the attack's
  modifiers instead. A 1 always misses, so that's no setting ("it's always true"). A rule that
  needs more listens to the attack's events, so base needs no hooks for it: "to leverage our
  pubsub to make the base as clean as possible." A campaign that confirms criticals or fumbles (Echo House)
  gives each unit subscriptions that roll again: one hears its own `potential_hit` when it's a
  critical hit and makes it a plain hit if the second roll misses; one hears `fumble`
  and publishes the campaign's own `fumble_confirmed` if the second roll misses too. The second
  roll uses the first roll's bonuses, against the armor class the first roll's defense gathered,
  and publishes nothing of its own. The book confirms neither.
- A **critical hit** doubles all of the attack's damage dice, Sneak Attack's included, and none of
  the flat amounts, by the book.
- `damage_modifiers`: source, target, what caused it (an attack, a failed or successful save),
  critical hit. On the target's board. Gathers the damage's parts, each one type's dice and flat
  amount kept apart (a flame tongue rapier is piercing 1d8 + 3 and fire 2d6; one hit can hold two
  parts of one type, like a rapier's piercing and Sneak Attack's), and changes: changes to one
  type (Heavy Armor Master on nonmagical bludgeoning, piercing and slashing) and changes to the
  whole hit (Uncanny Dodge, half damage on a successful save). A change either adds an amount,
  positive or negative, or multiplies by a factor: "we can just have negative and positive numbers
  and 2 and .5."
- `damage`: the damage dealt, after it has come off the target. On the target's board. Worked out
  in a fixed order, in code, following the book: "collect all the parts by type, apply an
  resistances necessary, add the types together, and apply any modifications that are supposed to
  happen to the whole number (Uncanny Dodge) then." So: roll each part's dice and add its flat
  amount, add up the parts of each type, apply that type's changes and then the target's
  defenses (immunity, or else resistance and vulnerability, each a multiplier), add the types
  together, apply the whole hit's changes, and round down once, at the end. Then temporary hit
  points, then hit points come off; if that drops the unit to 0, `drop_to_zero` comes next; and
  only then is `damage` published, so a unit the damage killed can't respond to it ("It also
  prevents confusion where a dead man uses Hellish Rebuke"). Responses: concentration save,
  Hellish Rebuke (a reaction), regeneration stopped by fire or acid.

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

- `saving_throw_modifiers`, `saving_throw_adjudication` and `saving_throw`: the unit, the ability
  (or a death save), the difficulty, the source. Modifiers: advantage (Magic Resistance against
  spells), bonuses (Bless, Aura of Protection), automatic failure (Strength and Dexterity saves
  while paralyzed or stunned). Adjudication, after the die: Bardic Inspiration, Lucky. Outcome:
  Legendary Resistance turns a failure into a success. Then what the save was for happens.
- `ability_check_modifiers` and `ability_check`: the unit, the ability and skill, the difficulty or
  the opposing check. Grappling and shoving contests; initiative is a Dexterity check. Jack of All
  Trades, Reliable Talent.

### Spells and concentration

- `spell_cast_attempt` and `spell_cast`: the caster, the spell, the slot level, targets or area.
  Attempt: Counterspell; missing components (Silence); the Room settles which squares an area
  actually covers (a wall blocks a cone or a line, though Fireball spreads around corners).
  Doing: concentration starts; Mage Slayer.
- `concentration_start`: published by the spell's effect, on the caster's board. The caster and
  the spell. Any other spell the caster was concentrating on ends.
- `concentration_end`: published by the spell's effect, on the caster's board. The caster, the
  spell, why it ended (failed check, the caster ending it, a new concentration spell,
  incapacitated, dead). Every effect of that spell ends.

### Effects, resources and rests (each unit's board)

- `effect_start_attempt` and `effect_start`: the unit, the effect, its source, how long it lasts.
  Attempt: immunity to a condition stops it. Doing: the effect starts listening.
- `effect_end`: the unit, the effect, why. Effects that depend on it end too.
- `resource_spend_attempt` and `resource_spend`: the unit, the resource (action, bonus action,
  reaction, movement, spell slot, a feature's uses, hit dice), the amount. Attempt: refused if the
  unit hasn't enough (nothing goes below zero); Action Surge adds an action.
- `short_rest` and `long_rest`: published for each unit on its own board, since in 5e every
  creature rests on its own (spends its own hit dice; one can finish a long rest while another is
  interrupted). Resources recover (Lucky's luck points, on a long rest); hit dice are spent on a
  short rest. Resting is an effect on the unit (see Time). The two events are built; the resting
  effect that publishes them comes later.

### Time (published by the Clock, on the clock's board)

- `time_passes`: how long, and the time now. In a fight the clock moves 6 seconds for each round, so
  there's one source of time across fights. Between fights the Clock keeps a list of what's due and
  when: checks for the unexpected, dawn, and each effect with a duration, which tells the Clock when it ends (Mage
  Armor's 8 hours). When the app moves time on ("travel to town", "until sundown"), the Clock jumps
  from one due time to the next, so things happen in time order and nothing hears about time unless
  something of its own is due: if a spell runs out at minute 40 and something turns up at minute 50,
  the spell has ended first. Character actions slot in between. Effects that last rounds still count
  turns.
- `dawn`: the day's new start, at a time set in data files. Uses that come back "at dawn" (many
  magic items) recover. Many things listen for it, all on the clock's board.
- Built so far (base/lib/clock.py): the Clock and its board, moving time on in order with
  `time_passes`, `dawn` and `unexpected_event_check`, dawn first when both fall at once. A check
  comes each short rest's length; when the characters say they want to rest, the rest has one come
  at its start, so the checks line up with it. A round is 6 seconds, though no fight moves the
  clock yet. Effects' durations and rests come later.
- Resting is an effect on the unit, started by `effect_start` like any other. When a group rests,
  the app asks each unit to rest and tells it whether it's on watch; there's no Party object. The
  effect counts `time_passes` until the rest is long enough (book: 1 hour short, 8 hours long),
  watches for what interrupts it (book, for a long rest: an hour or more of walking, fighting,
  casting spells or the like; a campaign can be stricter), and then publishes `short_rest` or
  `long_rest`. Both the lengths and what interrupts a rest are data-file settings, since tables
  house rule them.
- `unexpected_event_check`: time to roll for something unexpected, once each short rest's length
  (an hour by the book, set in data files). Checks run all the time, day and night, and are always
  on the Clock's list; what changes is who listens. A watch has no event of its own: it's a
  stretch of checks, and a rest hands them out to the characters on watch. During a rest, the rest
  is split into equal watches, one for each character taking a watch; the count comes from a data
  file or is set when the party rests, and a campaign can fix a watch's length instead. Each Unit
  knows whether it's on watch, so the event names no one. The Room the party is in rolls on the
  table of unexpected events for its area, which its data file names (rooms in one area can share
  a table). A unit with its own chance of turning up, such as one hunting the party, rolls that
  chance. The units on watch keep watch. During the day the listener may be only the DM, through
  the app's controller.
- `unexpected_event`: published by the Room or unit that decided something happens, with what it is
  and where: in a dungeon, a monster stumbling on the party; in town, a pickpocket or a vendor who
  won't let go. The units on watch pick it up (and may spot it in time); a fight can start, which
  can interrupt a rest.

## 4. What lives in code

Everything else lives in data files. [data_files.md](data_files.md) says what they hold and how
a rule is written in one.

- The event core: boards, subscribers, subscriptions, delivery, order and the event log.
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

Ideas Joseph agreed with, for after this design. The first three are done:

1. **An event log.** Done: see "The event log" in section 2. It gives a readable transcript of
   any fight, lets tests check that events happened in a given order rather than compare win
   rates, and can give the encounter manager an undo (replay the log up to a point).
2. **A speed check early.** Thousands of simulated fights, each publishing events for every step
   and every roll, could be slow in plain Python. `tools/time_events.py` times attacks, and
   movement one square at a time with stand-in events, so we see whether steps need to be coarser
   before the data files are built around them.
3. **A throwaway prototype.** Done: PR 4, never merged, tried the core with Shield, Uncanny Dodge,
   Bless and concentration, and this core was built from it.
4. **Grow the data-file pieces from real rules.** Writing the 15 conditions in the rule shape
   first shows which `if` tests and `then` outcomes are really needed before any are coded.

## 6. Open questions

None right now. [data_files.md](data_files.md) has its own.
