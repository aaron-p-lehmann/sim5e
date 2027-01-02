# Rooms, motion and basic controllers

A design for one pull request: the Room, units moving through it cube by cube, opportunity
attacks, and a simple controller that takes a unit's turn, with the Echo House rules for them
built in the same pull request: "logic that I need for my game that isn't covered in base is
something I want to have sooner rather than later." It builds on [events.md](events.md) (the Room
as the publisher for the place, the room's geometry kept in code) and
[data_files.md](data_files.md). Names in `backticks` are proposed and can change.

## 1. Cubes and rooms

- The space is **5-foot cubes**, each named by whole numbers `[x, y, z]`, with `z` counting
  5-foot steps up. Height matters from the start: Echo House "has both fliers and pits, as well as
  climbing on huge enemies, and falling is a large part of the combat."
- A **Room** is code: a slotted dataclass holding its frozen layout from a room data file, the way
  a Unit holds its stats, plus its own board (`room:<name>`).
- A room's data file gives, from a new abstract mixin `base/datafiles/mixins/room.json` with its
  schema in `base/datafiles/schemas/room.json`:
  - `size`: `[width, length, height]`, in cubes. Every cube inside the room is solid or open;
    nothing goes past the room's edge, and its bottom counts as solid ground. (Joseph: "Why not
    have cubes that characters can occupy, cubes they can't, and the edge of the room?")
  - `solid`: boxes of cubes nobody can be in, each a corner, a size and `climbable`: walls, the
    ground, each story's floor, ledges, stairs. A wall takes up a whole cube, which isn't exactly
    how Echo House runs things, "but it's basically how I run things." Thin walls between two open
    cubes (a door, a fence) can come later as edges. A tower of several stories is its floors and
    ledges as solid cubes, with open cubes under and over them; a pit is a column with no solid
    cubes down to a lower level.
  - `difficult_terrain`: boxes of open cubes that cost an extra 5 feet to walk into, so two
    stories over one square can differ.
  - `hidden`: boxes of open cubes a unit takes for solid until it learns of them, like a hidden
    pit. Traps come later.

## 2. Units as boxes of cubes

- Each unit takes up a **box of cubes**. "The cubes represent the space opponents can't walk
  through, not the actual shape of the creature," so the box is the design, not a stand-in for
  real shapes.
- A box is its footprint, `space_feet` / 5 cubes on each side (at least one, so a Tiny creature
  takes a whole cube), and a height in cubes, `height_squares`, a new field in each size's data
  file. The book gives creatures no height, so base makes every size as tall as it's wide (Tiny,
  Small and Medium 1, Large 2, Huge 3, Gargantuan 4).
- A unit stands on the nearest solid cube below its box, or on the room's bottom. A walking unit
  stands there; a flier can be above it.
- **Echo House** (its own size and species files): Medium is 2 cubes tall. A species has a body
  plan, `upright` (humanoids) or `lengthwise` (quadrupeds, birds, serpents), because "prone units
  or quadrupeds/birds have their large dimension in the xy plane, humanoids standing up are in
  the yz plane." A lengthwise box lays its long side flat, so a Medium wolf is 1 by 2 cubes on the
  floor and 1 high. Prone turns an upright unit lengthwise and standing turns it back, each
  needing the cubes it would take to be free. The long side points the way the unit last moved,
  along whichever of across or along it moved more (a diagonal step keeps the way it pointed);
  a fight's file sets it where a unit starts.

## 3. Where things are: the Room's two maps

The Room keeps where everything is, in two maps, so both questions are one lookup: "Characters
won't be able to hardly do anything in combat without checking both."

- By object: `{object_id: {"occupies": [cubes], "threatens": [cubes]}}`.
- By cube: `{cube: {"occupied_by": [object_ids], "threatened_by": [unit_ids]}}`.

This replaces data_files.md's line that put position on the Unit.

- One Room method changes both maps, and it's the only way anything moves, so the two can never
  disagree.
- Ids are the ids the core already makes at runtime for boards (`unit:goblin-2`), so the log and
  the maps name things the same way.
- The cubes a unit occupies change at every step. The cubes it threatens (those within reach of
  its box) are worked out where a move ends, since nobody else moves while a unit is moving: the
  Room listens for `move` on its own board, for every move, forced ones included, so a unit
  pushed in the middle of someone else's move threatens the right cubes the moment it lands.
  They're worked out again when a unit's reach changes. A unit that can't react right now still
  threatens its cubes; the opportunity attack itself checks whether its owner can act.
- A cube holds one object. A unit with `enters_occupied_cubes` in its file can move into a cube
  someone else occupies, and nobody without it can move into that unit's cube; `occupied_by` lists
  both. Echo House's flying heads have it. They impose nothing on the unit they're with: "It's
  just annoying in fiction, not mechanically."
- By the book, a unit can move through an ally's cubes but not an enemy's, and can't end its move
  in another's. The book's exception for creatures two sizes apart comes later.

## 4. Distance and paths

- **Distance** between two units is measured between the nearest cubes of their boxes: the
  largest of the three counts (across, along, up), times 5. Every cube costs 5 feet, diagonals
  included, in base and in Echo House. A setting for the DMG's 5-10-5 variant would go next to the
  attack rules, but nothing would set it yet, so there's none. Reach, areas and falling all ask
  the Room through this one distance.
- The Room finds paths, with a search written here (the standard library's `heapq`, cheapest path
  by movement cost), and the controller only says where it wants to end up.
  - A cube's cost is the Room's own geometry, worked out in its code: 5 feet, 5 more in difficult
    terrain. A step up one cube is stairs or a slope, at no extra cost; a step up two or more is
    a climb, 5 more a cube without a climbing speed. A flying speed moves in any direction.
  - The search for a unit avoids only the hidden cubes that unit knows about. The Room keeps, for
    each unit, the hidden cubes it knows: none at the start, learned by falling through them, and
    later by spotting them (a check, once checks are built). What isn't hidden everyone knows.
  - A walker steps on the level and stands on what's there: where the way is open, on what's
    under it, at most one cube down; where solid cubes block it, on top of them. Up one cube is
    stairs; more is a climb, allowed only past climbable cubes, even with a climbing speed, which
    only saves the extra cost.
  - A step that would leave a cube threatened by an enemy gets a large extra cost, so the search
    avoids it when another path exists but takes it when it's the only way in. It counts only
    enemies who still have their reaction and whose opportunity attacks the mover isn't immune to.

## 5. Motion

A unit publishes its own motion, since the moving is its own doing; the Room publishes only what
it does itself, like dropping a unit that falls. A whole move goes like this:

1. The controller names where the unit wants to end up (in reach of its target, say), and the
   Room's search (section 4) finds the path there, as the unit knows the room. There's no
   `move_attempt`, since the path comes from the Room's own search.
2. The unit steps along the path, one cube at a time. For each step:
   1. The Room checks the next cube can be entered (not solid, not full) and picks the speed for
      the step from the ones that allow it, by the mover's speed preferences and the movement
      rules (below): a unit whose walking is used up flies the step if it has flight left. The
      move ends here if no speed allows the step, or it costs more than the mover's movement
      left.
   2. The mover publishes `leaving_cube`: the mover, the cube it leaves and the cube it enters,
      on its own board and on the boards of the units threatening the cubes it leaves. Rules
      that act before the mover leaves listen here: an opportunity attack, "right before the
      creature leaves your reach", and whatever stops the mover (speed 0).
   3. The mover checks it's still standing and still able to move. If not, the move ends here.
   4. The cost comes off its movement left, the Room moves it, and the mover publishes
      `entering_cube` on the room's board, since the rules that care are about places. Rules
      about where the mover now is listen here: a hidden pit or trap, Spike Growth, an area's
      edge.
   5. If nothing is under the mover now (it walked onto a hidden pit), the Room drops it, as
      Falling says below, and the move ends here.
3. The mover publishes `move` on the room's board: the cubes it walked, so a rule that cares
   where a move ended can read it, and the Room works out threatened cubes again.

- Each unit has its **movement** this turn (`base/lib/movement.py`): the feet it has left, set
  to its fastest speed when its turn starts, and what it has moved, in all and by each speed. The
  Room's `MovementRules` say how speeds share those feet. The book's rule (PHB chapter 9,
  Movement and Position, Using Different Speeds): switching to a speed subtracts every foot moved
  so far from it, so the Room takes the cheapest speed that allows a step. Echo House's rule
  (echo/docs/design/house_rules.md): each speed counts only its own feet, so a unit walks where
  it can and saves a slow flying speed for where it must fly, and the path search tells paths
  apart by the feet each speed has left. A step that starts with nothing under the unit flies; a
  climb flies first. Otherwise a unit moves by the speeds it would rather use, first choice
  first, a controller setting, `speed_preferences`: base's creature controller walks first, a
  bird's file would put flying first and a flying fish's swimming. Movement moves onto resource
  events when actions do.
- **Falling**: a unit with nothing under it falls: when it enters a cube over a pit, or a flier is
  knocked prone or its speed drops to 0. `fall`, on the room's board, carries the height, and is
  the falling damage's cause, so feather fall or Slow Fall change that damage. By the book, 1d6 bludgeoning per 10 feet, at most 20d6,
  and it lands prone.
- Forced movement publishes the same events with the mover marked unwilling, so it provokes no
  opportunity attacks. Teleporting, Dash and Disengage come later.
- **Climbing onto a bigger creature** (Echo House has several fights with it) comes in its own
  pull request: the climber's position moves with the creature, and getting on is a contest.

## 6. Opportunity attacks

A `ReactionOption` every unit gets, in code until abilities come from data files. It listens on
its owner's board for `leaving_cube`, which only reaches the units threatening the mover, and acts when an enemy who chose to move leaves a cube its
owner threatens for one it doesn't, if its owner can still react. It attacks with its owner's
melee attack and spends the reaction, like every reaction option.

## 7. Sides

A fight puts each unit on a side, such as `party` or `monsters`, in a `side` field on the Unit. An
enemy is a unit on another side. A creature's own file doesn't say its side, since the same goblin
can fight for either.

## 8. Basic controllers

- The Controller holds its frozen settings, the object built from its controller data file (the
  first code in `base/lib` to use the generated classes). Units stay on the stand-in `UnitStats`,
  which gains a speed, a size and a reach, until a party is statted out.
- The Controller gets a `take_turn` method, and the Fight a `take_turn` that starts a unit's turn
  and asks its controller to take it. Rounds, a turn's end and deciding who won come with the
  simple fight.
- This pull request reads two settings:
  - `target_preferences`: `nearest` and `lowest_hit_points`. A file naming `concentrating` or
    `last_attacker` gets a clear error until they're built.
  - `risks_opportunity_attacks`: when true, the path search drops the extra cost on steps that
    provoke. "There's all sorts of nuances to movement and AoAs, but it isn't necessary
    immediately."
- The rule: pick a target; if it isn't in reach, move along the cheapest path to a cube within
  reach of it; then, if it's in reach, attack once with the unit's melee attack. `keeps_distance_feet`,
  `retreats_below_hit_points_percent` and `rations_resources` go unread for now.

## 9. What the event core needs

Nothing new. `leaving_cube` and `entering_cube` carry no results, so they're frozen. An
opportunity attack is a whole attack published on other boards while the room's board is
delivering `leaving_cube`, which the core already handles. `tools/time_events.py` switches from
its stand-in movement events to the real ones, and I'll post its numbers on this pull request.

## 10. Not in this pull request

Line of sight, cover, areas, climbing onto creatures, teleporting, the action economy beyond one
attack and a move, rounds and deciding who won, and hooking Units up to the creature files.
