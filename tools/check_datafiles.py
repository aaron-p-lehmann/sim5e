"""Check every data file in the repo, for `tox -e lint`: the linters' rule applied to data files
(base/docs/design/data_files.md, section 4). An abstract file is checked against its schemas only
for the values it gives. Every other file is checked in full and then made into an object of its
class, so a problem only making it finds, such as an entry inheriting an abstract file, fails
lint rather than the program's start. It needs the classes built (tools/generated.py). Prints
each problem and fails if there are any.

    python3 -m tools.check_datafiles
"""

import pathlib
import sys

import base.lib.datafiles.checker
import base.lib.datafiles.loader
import base.lib.datafiles.objects
import base.lib.datafiles.values
import base.lib.generated


def problems(root: pathlib.Path, folders: tuple[str, ...]) -> list[str]:
    """What's wrong with the data files in folders, each problem naming its file and field.

    Arguments:
        root: the repo's top folder, which the files' paths are counted from.
        folders: the folders whose data files are checked.
    """
    loader = base.lib.datafiles.loader.Loader(root)
    checker = base.lib.datafiles.checker.Checker(loader)
    found: list[str] = []
    for name in base.lib.generated.data_file_names(root, folders):
        try:
            if loader.is_abstract(name):
                checker.check(name)
            else:
                base.lib.datafiles.objects.build(checker, name)
        except base.lib.datafiles.values.DataFileError as error:
            found.append(str(error))
    return found


def main() -> int:
    """Print every problem in the repo's data files. Returns the exit code: 1 if there are any."""
    found = problems(pathlib.Path("."), base.lib.generated.DATA_FOLDERS)
    for problem in found:
        print(problem)
    return int(bool(found))


if __name__ == "__main__":
    sys.exit(main())
