"""Reading a data file with everything it inherits merged in (base/docs/design/data_files.md,
section 3).

A file names its parents in an `inherits` list, each by its path from the repo's top folder. The
loader lines up every ancestor once, each parent's own ancestors before it, so a file that two
parents share gives its lists once, not twice. Then it merges along that line: each file on it
takes away what its `remove` names, which must be something that file's own ancestors gave, then
merges its own values over everything merged so far (base/lib/datafiles/merge.py). The file
itself goes last. An object inside a file can inherit the same way, which is how a stack of
levels or species is written; it keeps its `inherits`, which says what class it's an object of.
"""

import copy
import dataclasses
import json
import pathlib

import base.lib.datafiles.merge
import base.lib.datafiles.values

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject


def parents_of(values: JsonObject, field: str) -> list[str]:
    """The `inherits` list of a file or object, once it's sure it is a list of paths.

    Arguments:
        values: the file or object, as it's written.
        field: where it is, for the message, so a string written in place of a list is named
            rather than read a letter at a time.
    """
    key = base.lib.datafiles.values.INHERITS
    parents = values.get(key, [])
    if not isinstance(parents, list):
        raise base.lib.datafiles.values.DataFileError(f"{field}/{key}: give a list of paths")
    return base.lib.datafiles.values.as_names(parents, f"{field}/{key}")


def removal_of(values: JsonObject, field: str) -> JsonObject:
    """The `remove` of a file or object, once it's sure it is an object, shaped like the values.

    Arguments:
        values: the file or object, as it's written.
        field: where it is, for the message.
    """
    key = base.lib.datafiles.values.REMOVE
    return base.lib.datafiles.values.as_object(values.get(key, {}), f"{field}/{key}")


def own_values(values: JsonObject) -> JsonObject:
    """A file's or object's values without the keys that belong to it alone, which its children
    don't inherit."""
    return {
        key: value
        for key, value in values.items()
        if key not in base.lib.datafiles.values.OWN_KEYS
    }


@dataclasses.dataclass(frozen=True, slots=True)
class Loader:
    """Reads data files and schema files from one folder, merging in what each inherits.

    Fields:
        root: the folder that every file's path, and every path in `inherits` and `$ref`, is
            counted from. For the program it's the repo's top folder, so a campaign's file can
            inherit "base/datafiles/mixins/creature.json"; a test reads from a folder of its own.
        read_before: each file read so far, by its path, so each is read from disk once. The
            Loader is frozen, so the dict can't be swapped, only filled.
    """

    root: pathlib.Path
    read_before: dict[str, JsonObject] = dataclasses.field(default_factory=dict)

    def read(self, name: str) -> JsonObject:
        """The file at name as it is on disk, with nothing merged in. Each call gets a copy of
        its own, so no caller can change what the next one reads."""
        if name not in self.read_before:
            try:
                with open(self.root / name, encoding="utf-8") as handle:
                    values: JsonValue = json.load(handle)
            except (OSError, json.JSONDecodeError) as error:
                raise base.lib.datafiles.values.DataFileError(f"{name}: {error}") from error
            if not isinstance(values, dict):
                raise base.lib.datafiles.values.DataFileError(
                    f"{name}: a data file holds one object"
                )
            self.read_before[name] = values
        return copy.deepcopy(self.read_before[name])

    def is_abstract(self, name: str) -> bool:
        """True if the file at name says it's abstract. The files that inherit it aren't."""
        return self.read(name).get(base.lib.datafiles.values.ABSTRACT, False) is True

    def ancestors(self, parents: list[str], inheriting: tuple[str, ...]) -> list[str]:
        """Every file that something with these parents inherits from, in the order they're
        merged: each parent's own ancestors before it, and each file once, the first time it
        comes up.

        Arguments:
            parents: the `inherits` list of the file or object.
            inheriting: the files on the way down to here, so a file that inherits from itself,
                however far down, is named with the files it goes through.
        """
        line: list[str] = []
        for parent in parents:
            if parent in inheriting:
                raise base.lib.datafiles.values.DataFileError(
                    f"{parent}: inherits from itself through {list(inheriting)}"
                )
            grandparents = parents_of(self.read(parent), parent)
            for ancestor in [*self.ancestors(grandparents, (*inheriting, parent)), parent]:
                if ancestor not in line:
                    line.append(ancestor)
        return line

    def inherited(self, values: JsonObject, field: str, inheriting: tuple[str, ...]) -> JsonObject:
        """What a file or object's ancestors give it, merged along their line: each one takes
        away what its own `remove` names, then merges its own values over everything so far.

        Arguments:
            values: the file or object, as it's written.
            field: where it is, for the messages.
            inheriting: the files on the way down to it (see ancestors).
        """
        merged: JsonObject = {}
        line = self.ancestors(parents_of(values, field), inheriting)
        for index, name in enumerate(line):
            merged = self.merged_over(
                merged, self.read(name), name, (*inheriting, name), line[:index]
            )
        return merged

    def shares_ancestor(
        self, values: JsonObject, field: str, inheriting: tuple[str, ...], before: list[str]
    ) -> bool:
        """True if a file earlier on the line that isn't one of values' own ancestors shares one
        of them, as in a diamond: f inherits a and b, and a and b both inherit d.

        Arguments:
            values: a file on the line, as it's written.
            field: where it is, for the messages.
            inheriting: the files on the way down to values, ending with values' own file.
            before: the files earlier on the line.
        """
        own = set(self.ancestors(parents_of(values, field), inheriting))
        above = inheriting[:-1]
        return any(
            own & set(self.ancestors(parents_of(self.read(other), other), (*above, other)))
            for other in before
            if other not in own
        )

    def merged_over(
        self,
        merged: JsonObject,
        values: JsonObject,
        field: str,
        inheriting: tuple[str, ...],
        before: list[str],
    ) -> JsonObject:
        """values merged over merged, everything so far on a line, once what values' `remove`
        names is taken away.

        Arguments:
            merged: everything merged so far.
            values: the next file on the line, as it's written.
            field: where values are, for the messages.
            inheriting: the files on the way down to values, which its own ancestors are found
                from.
            before: the files earlier on the line, to tell whether a removal is clear.
        """
        remove = removal_of(values, field)
        if remove:
            given = self.inherited(values, field, inheriting)
            shares = self.shares_ancestor(values, field, inheriting, before)
            merged = base.lib.datafiles.merge.take_away(merged, remove, given, field, shares)
        return base.lib.datafiles.values.as_object(
            base.lib.datafiles.merge.merge(merged, own_values(values), field), field
        )

    def combined(self, values: JsonObject, field: str, inheriting: tuple[str, ...]) -> JsonObject:
        """A file or object with everything it inherits merged under it, and without the keys
        that belong to it alone.

        Arguments:
            values: the file or object, as it's written.
            field: where it is, for the messages.
            inheriting: the files on the way down to it (see ancestors).
        """
        given = self.inherited(values, field, inheriting)
        remove = removal_of(values, field)
        kept = base.lib.datafiles.merge.take_away(given, remove, given, field, False)
        return base.lib.datafiles.values.as_object(
            base.lib.datafiles.merge.merge(kept, own_values(values), field), field
        )

    def resolve(self, value: JsonValue, field: str, inheriting: tuple[str, ...]) -> JsonValue:
        """value with every object inside it that inherits combined with what it inherits, at
        any depth. Each such object keeps its `inherits`.

        Arguments:
            value: a value from a merged file.
            field: where it is, for the messages.
            inheriting: the files on the way down to value: the file being loaded, and the
                ancestors of each inheriting object value sits inside. So an object that
                inherits a file it's already inside, however far down, is named as a loop
                (see ancestors) rather than merged without end.
        """
        inherits = base.lib.datafiles.values.INHERITS
        result: JsonValue
        if isinstance(value, dict) and inherits in value:
            whole = self.combined(value, field, inheriting)
            inside = (*inheriting, *self.ancestors(parents_of(value, field), inheriting))
            result = {
                inherits: value[inherits],
                **{
                    key: self.resolve(item, f"{field}/{key}", inside)
                    for key, item in whole.items()
                },
            }
        elif isinstance(value, dict):
            result = {
                key: self.resolve(item, f"{field}/{key}", inheriting)
                for key, item in value.items()
            }
        elif isinstance(value, list):
            result = [
                self.resolve(item, f"{field}/{index}", inheriting)
                for index, item in enumerate(value)
            ]
        else:
            result = value
        return result

    def load(self, name: str) -> JsonObject:
        """The file at name with what it inherits merged in, and the objects inside it that
        inherit merged too. The file's own `inherits`, `remove`, `replace` and `abstract` are
        gone; its `schema` holds every schema file its ancestors name."""
        whole = self.combined(self.read(name), name, (name,))
        return base.lib.datafiles.values.as_object(self.resolve(whole, name, (name,)), name)
