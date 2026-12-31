# base/datafiles

The JSON files that describe the basic D&D 5e things the simulator needs, by the book
(base/docs/design/data_files.md). Each data file becomes a class of its own.

- `mixins/`: the abstract files, which are only ever inherited, such as Creature, Level and the
  sizes. Each names, in `schema`, the schema files for the fields it adds.
- `schemas/`: plain JSON Schema files for the mixins' fields, and for small parts they share.
- `classes/`, `species/`, `natural_attacks/`: the files built from the mixins. A species, like
  Human or Goblin, is one entry in a creature's `species` stack.
- `default_monsters/`: whole monsters as their stat blocks give them, like a goblin. A nameless
  goblin is made straight from its file; a named one, or one that differs, inherits it.
