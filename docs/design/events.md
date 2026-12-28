# Events: how the core is used, which events it needs, and what data files can set

A design to agree on before any of the events core is written. Nothing here is code yet. Names in
`backticks` are proposed names for events and data-file fields; they can all change.

The rules are the 2014 rules in the System Reference Document 5.1 (the free, openly licensed part
of the 2014 rules). Rule examples are described in my own words, not quoted.

## 1. Who uses the core

sim5e has three uses, and they need the same rules engine:

1. **Character creator and maintainer.** Builds a character from data files (race, class levels,
   choices, items) and keeps it between sessions: rests, spent hit dice and spell slots, damage
   taken outside a fight, levelling up.
2. **Encounter manager.** Helps the person running a game at the table. They enter initiative,
   choices and dice they rolled; the core keeps hit points, conditions, concentration and
   durations, and reminds them of what the rules trigger ("Iver must make a Constitution save to
   keep concentration").
3. **Fight simulator.** Runs whole fights many times with rolled dice, with behaviour objects
   choosing what each unit does.

The difference between the last two is only who answers two kinds of question, so the core asks
them through two replaceable objects:

- **Controller**: answers choices for a unit. Which action to take on its turn, which target,
  whether to spend its reaction on a Shield spell, which order to settle two things that happen at
  once. In the simulator a controller is a behaviour object (how a kind of unit fights). In the
  encounter manager it asks the person. In tests it gives scripted answers.
- **Dice**: rolls dice. Random (with a seed) in the simulator, entered by the person in the
  encounter manager, scripted in tests.

Scripted controllers and dice mean a unit test can check one rule with known rolls and choices,
without running a fight or relying on simulation results.

## 2. How events work

### Publishers, subscribers and subscriptions

- A **Publisher** sends events. Unit, Room and Fight are each publishers.
- A **Subscriber** receives them. Unit, Room and Fight are each subscribers too.
- A **Subscription** is one rule's hold on events: which events it responds to, what it does with
  each, and when it ends. One subscription can respond to several events. Hold Person, for
  example, responds to attack rolls against its target (advantage), to the target's turn ending (a
  save to end it) and to its caster's concentration ending (it ends).
- Specific rules can be Subscription subclasses (a death saving throw subscription, say), or a
  general subscription built from a data file (section 4).

Who publishes what:

- The **Fight** publishes the flow of the fight: start, rounds, turns, end.
- The **Room** publishes what depends on places: movement steps, entering and leaving areas.
- A **Unit** publishes what it does and what happens to it: its rolls, attacks, spells, damage it
  takes, effects on it, resources it spends.

Where an event goes: to every unit the event names (an attack names its attacker and its target),
then to the room they're in, then to the fight. A rule about a unit itself subscribes on that unit.
An aura or an area subscribes on the room. Fight-wide rules (lair actions, deciding who won,
logging) subscribe on the fight.

### Pairs of events

Most things a unit does come as a pair of events:

1. The **attempt**: gathers every modifier and settles the result. When dice are involved this is
   the roll (`attack_roll`, `damage_roll`, `saving_throw_roll`, `ability_check_roll`). Responses
   here can change the result: give advantage, add a bonus die, raise armor class, reroll, or stop
   the attempt.
2. The **doing**: the thing happens with that result (`attack`, `damage`, `saving_throw`,
   `ability_check`). Responses here react to what happened: a concentration save after damage,
   Hellish Rebuke, a poison rider on a hit. They don't change what happened.

Things with no dice get a pair too, so rules can step in before they happen: a step of movement
(an opportunity attack happens just before the mover leaves reach), a spell being cast
(Counterspell stops it), an effect starting (a creature immune to being poisoned stops the
poisoned condition).

The order of steps inside an action is fixed by the 5e rules and lives in code. For example, an
attack is: `attack_roll`, then `attack` (hit or miss decided), then on a hit `damage_roll`, then
`damage`.

### Order, interruptions and nesting

- **Rules that need no choice run first**, then **choices** (reactions and optional features). The
  5e rule for two things at once on a creature's turn is that whoever controls that creature picks
  the order; so choices are offered in initiative order starting with the unit whose turn it is,
  and the controller of that unit can be asked to order them.
- **A response can publish new events**, which finish before the outer event goes on. An
  opportunity attack is a whole attack in the middle of a step of movement. After any nested
  events, the outer event checks it still makes sense (a mover killed by the opportunity attack
  doesn't finish the step).
- **Reactions** are subscriptions that ask the unit's controller, and spend the unit's reaction if
  the answer is yes. A unit has one reaction per round, which limits most chains.

### Effects and how long they last

An effect is anything that sits on a unit for a while: a condition, a spell's effect, a feature
that has been switched on (Rage). It owns its subscriptions, has a source (who caused it), and
ends all of them together. How it ends is itself a subscription to an event:

- after a number of rounds, or at the start or end of someone's next turn
- when its source's concentration ends
- on a successful save at the end of the target's turn
- when something removes it (Lesser Restoration, the grappler being moved away)

## 3. The events

Each event lists what it carries, then examples of rules that respond to it. "Attempt" responses can
change the result; "doing" responses react to it.

### Fight flow (published by the Fight)

- `fight_start`: the units, the room, the initiative order. Lair setup; units that are surprised.
- `round_start`: the round number. Lair actions take their own place in the order, at count 20.
- `turn_start`: whose turn. The unit gets its reaction back; recharge rolls (Recharge 5–6);
  regeneration; death saving throws at 0 hit points; damage for starting a turn in an area (Spirit
  Guardians); effects that last "until the start of your next turn" end (Dodge).
- `turn_end`: whose turn. Saves to end an effect (Hold Person); effects that last "until the end
  of your next turn" end; legendary actions of other units.
- `round_end`: the round number.
- `fight_end`: which side won, or why it stopped.

### Movement and places (published by the Room)

- `step_attempt` and `step`: the mover, where from, where to, the cost in feet, and whether the
  mover chose to move (forced movement and teleporting don't provoke opportunity attacks).
  Attempt: speed 0 stops it (grappled, Sentinel); difficult terrain doubles the cost; opportunity
  attacks when leaving reach. Doing: Spike Growth damage for each 5 feet; Booming Blade.
- `area_entry` and `area_exit`: the unit and the area (a spell's area, a hazard). Spirit Guardians
  or Moonbeam the first time a unit enters on a turn.

### Attacks

- `attack_roll`: attacker, target, the attack used (melee or ranged, weapon or spell), distance,
  the d20s, the total, the target's armor class. Advantage and disadvantage (being prone, blinded
  or invisible; Pack Tactics; a ranged attack with an enemy next to you; long range), cover
  raising armor class, bonus dice (Bless, Bardic Inspiration), Cutting Words, Lucky, an automatic
  critical hit on a paralyzed target within 5 feet. Shield raises armor class once the attacker
  knows the roll hits.
- `attack`: the same, with hit or miss and whether it's a critical hit. On a hit: riders (grapple,
  a poison save), Stunning Strike, Sentinel. On a miss: Riposte.
- `damage_roll`: source, target, damage dice and amounts by type, critical hit, and what caused it
  (an attack, a failed or successful save). Extra dice (Sneak Attack, Divine Smite), Uncanny Dodge
  halving it, Heavy Armor Master, Evasion on a save.
- `damage`: the amounts taken after resistance, vulnerability, immunity and temporary hit points,
  hit points before and after. Concentration save, Hellish Rebuke, regeneration stopped by fire or
  acid.

### Hit points, dying and death

- `drop_to_zero_attempt` and `drop_to_zero`: the unit, the damage left over. Attempt: Relentless
  Endurance or Undead Fortitude keep it at 1 hit point; damage left over at least its maximum hit
  points kills it outright. Doing: unconscious and dying, or dead.
- `death`: the unit and the cause. Its concentration ends; the fight checks whether a side is down.
- `healing_roll` and `healing`: the amount. Bonus healing (Disciple of Life). Doing: a dying unit
  wakes up and its death saves reset.
- `temporary_hit_points`: the amount. Temporary hit points don't add up; the unit keeps the higher.

### Saves and ability checks

- `saving_throw_roll`: the unit, the ability (or a death save), the difficulty, the source, the
  d20s and the total. Advantage (Magic Resistance against spells), bonuses (Bless, Aura of
  Protection), automatic failure (Strength and Dexterity saves while paralyzed or stunned),
  Legendary Resistance (turn a failure into a success), Indomitable.
- `saving_throw`: success or failure. What the save was for happens (the effect starts, the damage
  is halved).
- `ability_check_roll` and `ability_check`: the unit, the ability and skill, the difficulty or the
  opposing check. Grappling and shoving contests; initiative is a Dexterity check. Jack of All
  Trades, Reliable Talent.

### Spells and concentration

- `spell_cast_attempt` and `spell_cast`: the caster, the spell, the slot level, targets or area.
  Attempt: Counterspell; missing components (Silence). Doing: concentration starts; Mage Slayer.
- `concentration_end`: the caster, the spell, why it ended (failed save, a new concentration
  spell, incapacitated, dead). Every effect of that spell ends.

### Effects, conditions and resources

- `effect_start_attempt` and `effect_start`: the unit, the effect, its source, how long it lasts.
  Attempt: immunity to a condition stops it. Doing: the effect's own subscriptions start.
- `effect_end`: the unit, the effect, why. Effects that depend on it end too.
- `resource_spend_attempt` and `resource_spend`: the unit, the resource (action, bonus action,
  reaction, movement, spell slot, a feature's uses, hit dice), the amount. Attempt: refused if the
  unit hasn't enough (nothing goes below zero); Action Surge adds an action.
- `rest`: short or long. Resources recover; hit dice are spent on a short rest.

## 4. What lives in data files, and what lives in code

### Data files

- **Units**: ability scores, armor class, hit points, speeds, saves, skills, resistances,
  vulnerabilities, immunities, senses; actions (attack bonus, reach or range, damage dice and type,
  save difficulty, area); resources and how they recover; which features, spells and behaviour
  the unit has.
- **Rules**: conditions, features, spells, magic items and monster traits, each a list of rules
  in the shape below.
- **Behaviour settings**: the knobs of a behaviour (who to target first, when to retreat).
- **Fights**: the room, the units and where they start, anything fixed about the fight.
- **Characters**: race, class levels and the choices made at each.

Schemas check every file when it's loaded, and files can inherit from other files (that part
belongs to the data-file design, not this one).

A rule says when it responds, what must be true, and what it does. A sketch of the shape, not a
final format:

```json
{
  "name": "Pack Tactics",
  "when": "attack_roll",
  "if": [
    {"is": "attacker", "who": "self"},
    {"ally_within": {"feet": 5, "of": "target", "able_to_act": true}}
  ],
  "then": [{"give": "advantage"}]
}
```

A condition is a named list of rules:

```json
{
  "name": "prone",
  "rules": [
    {"when": "attack_roll", "if": [{"is": "target", "who": "self"}, {"distance_at_most": 5}],
     "then": [{"give": "advantage"}]},
    {"when": "attack_roll", "if": [{"is": "target", "who": "self"}, {"distance_more_than": 5}],
     "then": [{"give": "disadvantage"}]},
    {"when": "attack_roll", "if": [{"is": "attacker", "who": "self"}],
     "then": [{"give": "disadvantage"}]}
  ]
}
```

A spell adds how long it lasts and how it ends:

```json
{
  "name": "Hold Person",
  "concentration": true,
  "lasts": {"rounds": 10},
  "start": {"saving_throw": "wisdom", "difficulty": "caster_spell_save"},
  "gives": ["paralyzed"],
  "ends": [{"when": "turn_end", "whose": "target", "saving_throw": "wisdom"}]
}
```

A choice, such as a reaction, adds `"asks": "controller"` and what it spends, `"spends":
"reaction"`. The opportunity attack itself can be a rule like this in `base`.

### Code

- The event core: publishers, subscribers, subscriptions, delivery, order, nesting.
- The order of steps inside each action (attack, damage, movement, the turn), which is 5e rules
  that don't change.
- The room's geometry: distance, reach, areas, line of sight, cover.
- The words data files can use: each `if` test (`ally_within`) and each `then` outcome (`give`) is
  a small class registered under its name. `base` registers the 5e ones; a campaign such as `echo`
  can register more.
- Behaviours: how a kind of unit picks what to do, reading its behaviour settings.
- Any rule the words can't say: a Subscription subclass registered under a name, which a data file
  names.

### Tests this makes possible

- **Unit tests**: each `if` test and `then` outcome; each condition or feature, by publishing one
  event to a tiny fight with scripted dice and controller.
- **Component tests**: an action's steps together (an attack against a unit with Shield and
  Uncanny Dodge).
- **End-to-end tests**: a few whole fights.

## 5. Open questions

1. Is the 2014 System Reference Document the right rules set, or should sim5e follow the 2024 rules
   (or be able to do both)?
2. Should Shield and similar "when you're hit" reactions respond in `attack_roll` (before the hit
   is settled) or in `attack`? This design puts them in `attack_roll`, so `attack` never changes.
3. Is delivering an event to the units it names, then the room, then the fight the right way, or
   should subscribers subscribe to each publisher directly?
4. Is "rules that need no choice first, then choices in initiative order" the right order inside
   one event?
5. How deep can events nest, and what happens if a rule's response would trigger itself again?
6. How fine is movement: 5-foot steps on a grid, or distances in feet without a grid?
7. Should the encounter manager (a person entering rolls and choices) shape the core from the
   start, or come later?
8. How much of a behaviour goes in data files, and how much in code?
9. Does character upkeep (rests, levelling up) go through events too, or plain methods?
10. Do monsters die at 0 hit points by default, with death saves as a setting, or the other way?
11. Should data files be able to name code (a registered Subscription subclass), or should every
    rule be expressible in the data-file words?
