# base/datafiles/schemas

Plain JSON Schema files for the fields the mixins in `base/datafiles/mixins` add, and for small
parts they share, like a damage part. A `$ref` is a path from the repo's top folder: one to a schema
file pulls in that schema, and one to a data file means an object of that file's class.

A schema file's `properties` lists every field it allows, and its `required` the ones a file must
give. The checker makes any field that no schema a file names lists an error. A schema file doesn't
say so itself, with `additionalProperties: false`, because a file meets several schema files at
once, and each would refuse the others' fields; an object inside one schema file, like a rule, does.

Every object inside a schema file that lists fields of its own closes itself with
`additionalProperties: false`, so a misspelled key inside it is an error too. An object with no
fields of its own, like a level's `choices`, stays open until it's designed.

A schema file can take in another's fields with `allOf`, inline or by `$ref`; the checker counts
those as allowed. Small shared parts, like an ability's name or a damage type, are schema files of
their own, `$ref`'d where they're used. The level-number pattern, `^([1-9]|1[0-9]|20)$`, is the one
exception: written as a schema of its own inside `propertyNames`, the class generator turns it into
a key type of its own rather than a plain string, so it's written out in each schema that uses it.
