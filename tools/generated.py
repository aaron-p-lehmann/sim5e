"""Empty or build the dataclasses made from the schemas (base/lib/generated.py), for tox: its
clean env empties them, and its tests and lint envs build them first, so the tests and mypy use
classes from the schemas as they are now.

    python3 -m tools.generated clean   take the built dataclasses away
    python3 -m tools.generated build   empty the folder, then build them
"""

import pathlib
import sys

import base.lib.generated


def main(arguments: list[str]) -> int:
    """Do what the one argument says. Returns the exit code."""
    root = pathlib.Path(".")
    match arguments:
        case ["clean"]:
            base.lib.generated.empty(root)
            status = 0
        case ["build"]:
            base.lib.generated.build(root)
            status = 0
        case _:
            print(__doc__)
            status = 2
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
