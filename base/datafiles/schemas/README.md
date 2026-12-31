# base/datafiles/schemas

Plain JSON Schema files for the fields the mixins in `base/datafiles/mixins` add, and for small
parts they share, like a damage part. A `$ref` is a path from the repo's top folder: one to a schema
file pulls in that schema, and one to a data file means an object of that file's class.
