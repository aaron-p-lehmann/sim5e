# Rooms, motion and basic controllers

A design for one pull request: the Room, units moving across it square by square, and a simple
controller that takes a unit's turn. It builds on [events.md](events.md) (the Room as the
publisher for the place, `move` and `step`, the room's geometry kept in code) and
[data_files.md](data_files.md) (the Unit holds a frozen leaf and everything that changes, such as
its position). Names in `backticks` are proposed and can change.

## 1. Rooms

- A **Room** is code: a slotted dataclass holding its frozen layout from a room data file, the way
  a Unit holds its stats, plus its own board (`room:<name>`) and the units in it.
- The floor is **5-foot squares**, each named by whole numbers `[x, y]`, with `[0, 0]` in one
  corner. It's flat: no height, flying or climbing yet.
- A room's data file gives:
  - `size`: `[width, length]`, in squares.
  - `walls`: the squares nobody can enter. A wall takes up a whole square.
  - `difficult_terrain`: the squares that cost an extra 5 feet to enter.
  These come from a new abstract mixin, `base/datafiles/mixins/room.json`, with its schema in
  `base/datafiles/schemas/room.json`.
- **Where units are**: each Unit keeps its own position, its corner square nearest `[0, 0]`, as
  data_files.md already says. The Room holds the list of units in it, and a fight puts each unit
  in the room at its starting square.
- **Size**: a unit takes up `space_feet` / 5 squares on each side, and at least one square, so a
  Large ogre takes up 2 by 2. A Tiny creature takes one square too, for now.
- **Distance** between two units is measured between the nearest squares they take up. By the
  book (PHB "Playing on a Grid") every square costs 5 feet to enter, diagonals included, so the
  distance is the larger of the two counts across and along, times 5. The DMG's variant, where
  every second diagonal costs 10 feet, is a house rule: a `diagonals` setting in the movement
  rules, next to the attack rules, `every_square_5_feet` in base.
- **Who can pass where**, by the book: a unit can move through an ally's space but not an
  enemy's, and can't end its move in anyone's space. The exception for creatures two sizes apart
  comes later.
- The Room answers the plain questions as methods: the distance between two units, whether a unit
  could stand at a square, and the cheapest path for a unit from where it is to any square within
  some distance of a target (difficult terrain costing double). It settles a proposed path by
  hearing `move_attempt` on its own board (section 2).

## 2. Motion

A unit moves along a path of squares, publishing on the room's board:

1. `move_attempt`: the mover, its path, and whether it chose to move. The Room cuts the path short
   at the first square the mover can't enter, which only covers what the mover could know (walls,
   other units). A hidden pit trap will act on `step` instead. The path is changeable on the
   event, and the mover reads the settled path back once the attempt is done.
2. For each square on the settled path:
   1. `step_attempt`: the mover, the square it leaves, the square it enters, and the cost in feet,
      starting at 5. Difficult terrain adds 5. An opportunity attack hears it here, before the
      mover leaves its reach.
   2. The mover checks it's still standing (an opportunity attack may have dropped it) and that it
      has the movement left to pay the cost. If not, the move ends here.
   3. The cost comes off its movement left, its position changes, and it publishes `step`.
3. `move`: once the steps are done, the squares it actually walked, so a rule that cares where a
   move ended can read it.

Each unit has **movement left** this turn, set to its walking speed when its turn starts.

Forced movement, teleporting, Dash and Disengage come later.

## 3. Opportunity attacks

The first real reaction option. An opportunity attack listens on the room's board for
`step_attempt` and acts when an enemy who chose to move is leaving its owner's reach: from a
square within reach to one outside it. It attacks with its owner's melee attack, whose reach (5
feet unless a weapon says otherwise) sets how far the owner threatens. Like every reaction option,
it spends the owner's one reaction.

## 4. Sides

A fight puts each unit on a side, such as `party` or `monsters`, when it places the unit. An enemy
is a unit on another side. A creature's own file doesn't say its side, since the same goblin can
fight for either.

## 5. Basic controllers

- The Controller gets a `take_turn` method, and the Fight a `take_turn` that starts a unit's turn
  and asks its controller to take it.
- The Controller holds its frozen settings from the controller data file, the way a Unit holds
  its stats. This pull request reads two of them:
  - `target_preferences`: which living enemy to go after, narrowing by each preference in turn.
    This pull request handles `nearest` and `lowest_hit_points`.
  - `risks_opportunity_attacks`: when false, the path avoids leaving an enemy's reach where it
    can, and the unit stays put rather than provoke.
- The rule: pick a target; if it isn't in reach, move along the cheapest path to a square within
  reach of it; then, if it's in reach, attack it once with the unit's melee attack.

## 6. What the event core needs

Nothing new, as far as I can see. `move_attempt` and `step_attempt` are slotted, changeable events
like `potential_hit`, so the Room and difficult terrain can change them. An opportunity attack is
a whole attack published on other boards while the room's board is delivering `step_attempt`,
which the core already handles. `tools/time_events.py` switches from its stand-in movement events
to the real ones, and I'll post its numbers on this pull request.

## 7. Not in this pull request

Line of sight, cover, areas, height and flying, rounds and deciding who won, the action economy
beyond one attack and a move, and hooking Units up to the creature files (the stats stay the
stand-in `UnitStats`, gaining a walking speed, a size and a reach, until a party is statted out).
