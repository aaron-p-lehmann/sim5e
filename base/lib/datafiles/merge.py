"""Merging one file's values over another's, and taking away what a file removes
(base/docs/design/data_files.md, section 3). Nothing here reads a file: the loader
(base/lib/datafiles/loader.py) says what merges over what.

How two values merge depends on their kind:

1. A plain value, `null` included: the later one wins.
2. Two lists: joined in order.
3. Two objects: merged key by key, by these same rules. An object in the later one that says
   `"replace": true` takes the place of what the earlier one has under its key, whole, rather
   than merging with it.
4. An object or a list meeting anything of another kind is an error naming the field.

A file takes away what a parent gave with `remove`, shaped like the values: under a list's key,
the names of the items to take away; under an object's key, what to take away inside it.
"""

import base.lib.datafiles.values

type JsonValue = base.lib.datafiles.values.JsonValue
type JsonObject = base.lib.datafiles.values.JsonObject


def is_replacing(value: JsonValue, field: str) -> bool:
    """True for an object that says `"replace": true`.

    Arguments:
        value: a value from the file being merged in.
        field: where value is, for the message if its `replace` isn't true or false.
    """
    key = base.lib.datafiles.values.REPLACE
    replace = value.get(key, False) if isinstance(value, dict) else False
    if not isinstance(replace, bool):
        raise base.lib.datafiles.values.DataFileError(f"{field}/{key}: give true or false")
    return replace


def without_replace(value: JsonValue, field: str) -> JsonValue:
    """value with `replace` taken out of every object in it, at any depth, since the key is the
    merge's alone and means nothing once the merge is done. Each `replace` it takes out must be
    true or false, so a slip like `"replace": "yes"` is named wherever it is.

    Arguments:
        value: a value from the file being merged in.
        field: where value is, for the message.
    """
    result: JsonValue
    if isinstance(value, dict):
        is_replacing(value, field)
        result = {
            key: without_replace(item, f"{field}/{key}")
            for key, item in value.items()
            if key != base.lib.datafiles.values.REPLACE
        }
    elif isinstance(value, list):
        result = [
            without_replace(item, f"{field}/{index}") for index, item in enumerate(value)
        ]
    else:
        result = value
    return result


def merge(earlier: JsonValue, later: JsonValue, field: str) -> JsonValue:
    """later merged over earlier, by the rules in this module's docstring. The result holds no
    `replace`.

    Arguments:
        earlier: the value so far, from the files merged before.
        later: the value from the next file, which wins where the two differ.
        field: where the values are, such as "goblin.json/speeds", for the message if an object
            or a list meets something of another kind.
    """
    result: JsonValue
    if isinstance(earlier, dict) and isinstance(later, dict):
        is_replacing(later, field)
        result = dict(earlier)
        kept = {
            key: value
            for key, value in later.items()
            if key != base.lib.datafiles.values.REPLACE
        }
        for key, value in kept.items():
            if key in result and not is_replacing(value, f"{field}/{key}"):
                result[key] = merge(result[key], value, f"{field}/{key}")
            else:
                result[key] = without_replace(value, f"{field}/{key}")
    elif isinstance(earlier, list) and isinstance(later, list):
        start = len(earlier)
        result = earlier + [
            without_replace(item, f"{field}/{start + index}") for index, item in enumerate(later)
        ]
    elif earlier is None or later is None:
        result = without_replace(later, field)
    elif isinstance(earlier, (dict, list)) or isinstance(later, (dict, list)):
        raise base.lib.datafiles.values.DataFileError(
            f"{field}: an object or a list can only be merged with its own kind"
        )
    else:
        result = later
    return result


def is_named(item: JsonValue, name: str) -> bool:
    """True if a list item is name itself, or an object whose `name` is name."""
    return item == name or (isinstance(item, dict) and item.get("name") == name)


def without_last(items: list[JsonValue], name: str, count: int) -> list[JsonValue]:
    """items without the last count items that are, or are named, name.

    Arguments:
        items: the list to take them from.
        name: what the items to take away are, or are named.
        count: how many to take away, from the end.
    """
    kept: list[JsonValue] = []
    for item in reversed(items):
        if count and is_named(item, name):
            count -= 1
        else:
            kept.append(item)
    return list(reversed(kept))


def take_away(
    values: JsonObject, remove: JsonObject, given: JsonObject, field: str, shares_ancestor: bool
) -> JsonObject:
    """values with what remove names taken away. Each name must be something given holds, since a
    file can take away only what its own ancestors gave: a name none of them gave is most likely
    a misspelling, or a file reaching into a sibling parent's values. Only as many copies of a
    name go as given holds, from the end, so a copy a sibling parent gave stays.

    That goes wrong when a sibling parent shares one of the file's ancestors: the shared
    ancestor's copy comes early on the line, the sibling's after it, and the copies at the end
    aren't the file's own. So when values hold more copies of a name than given does and
    shares_ancestor is true, which copy to take away isn't clear, and it's an error.

    Arguments:
        values: everything merged so far.
        remove: the file's `remove`, or the part of it for one object inside the file.
        given: what the file's own ancestors gave, merged.
        field: where values are, for the messages.
        shares_ancestor: whether a parent beside the file, earlier on the line, shares one of
            its ancestors.
    """
    result = dict(values)
    for key, names in remove.items():
        place = f"{field}/{key}"
        if key not in given:
            raise base.lib.datafiles.values.DataFileError(
                f"{place}: removed, but no ancestor gave it"
            )
        current = given[key]
        if isinstance(names, dict) and isinstance(current, dict):
            inner = base.lib.datafiles.values.as_object(result[key], place)
            result[key] = take_away(inner, names, current, place, shares_ancestor)
        elif isinstance(names, list) and isinstance(current, list):
            kept = base.lib.datafiles.values.as_list(result[key], place)
            for name in base.lib.datafiles.values.as_names(names, place):
                count = sum(1 for item in current if is_named(item, name))
                if count == 0:
                    raise base.lib.datafiles.values.DataFileError(
                        f"{place}: removed {name!r}, but no ancestor gave it"
                    )
                if shares_ancestor and sum(1 for item in kept if is_named(item, name)) > count:
                    raise base.lib.datafiles.values.DataFileError(
                        f"{place}: removed {name!r}, but a parent beside this file shares an"
                        f" ancestor with it and gave {name!r} too, so which to take away isn't"
                        " clear; name them so they don't clash"
                    )
                kept = without_last(kept, name, count)
            result[key] = kept
        else:
            raise base.lib.datafiles.values.DataFileError(
                f"{place}: remove a list's items by name, or inside an object"
            )
    return result
