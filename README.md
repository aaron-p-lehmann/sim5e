# sim5e

An extensible D&D 5e character creator and maintainer, encounter manager and fight simulator.

Plain Python 3. Every code folder is a Python package (it has an `__init__.py`), and everything
runs from this top folder. Code imports by full path (`import tools.jsonfmt`, then
`tools.jsonfmt.dumps(...)`; see STYLE.md), with no changes to Python's import path.

## Layout

The code is split into generic 5e, each campaign, and the program that runs them, so a campaign
can be split into its own module or another one added. Each folder's README says what goes there.

- `base/`: generic D&D 5e and the simulator's mechanics. `datafiles/` holds the JSON that describes
  them (schemas in `datafiles/schemas/`), `lib/` the code that supports those files, `test/` its
  tests.
- `echo/`: the Echo House campaign, laid out the same way as `base/`.
- `app/`: running the program. `bin/` holds the code that runs it, `test/` its tests.
- `tools/`: tools for working on the repo, not part of the simulator. So far it holds
  `jsonfmt.py`, the repo's JSON layout, which `./lint.sh json` checks every JSON file against.
- `pyproject.toml`: the project's name, the Python it needs, its packages and its dev tools.
- `STYLE.md`: how the code is written and reviewed. It's the same style as Joseph's other code.

Imports go one way only: `echo/` may use `base/`, `app/` may use both, and `base/` uses neither.
A test folder gets an `__init__.py` with its first test, so two test folders can each have a file
with the same name, such as `test_unit.py`.

## Necessary tools

Python 3.13 and [tox](https://tox.wiki/) (`pip install tox`). Then, from this folder:

- `tox`: installs the project and its dev tools (the `dev` group in `pyproject.toml`: pytest,
  pytest-cov, flake8, pylint, mypy) into `.tox/checks` and runs the same checks as GitHub's `tests`
  check: every test with the 90% coverage floor, then `./lint.sh`. GitHub runs `tox` on every
  push to this repo and on pull requests from forks; a pull request from this repo shows the push
  run for its latest commit (`.github/workflows/tests.yml`). The first run installs; later runs
  reuse the install.
- `tox exec -e checks -- ./run_tests.sh json` (or `-- ./lint.sh pylint`, or
  `-- python3 -m pytest tools/test/test_jsonfmt.py`): one command with those tools, without running
  everything.

## Running things

All the tests at once: `./run_tests.sh`, or `python3 -m pytest` from this folder (`pytest.ini`
puts this folder on the import path for the tests, `pythonpath = .`). Every test is a pytest test.
It runs in two stages: every test but the end-to-end ones first, and then, only if they all pass,
the tests labelled `end_to_end`, which run whole fights and check their results.

The linters: `./lint.sh` checks that every JSON file is in `tools/jsonfmt.py`'s layout (two-space
indents, a coordinate such as `[4, 6]` on one line, since it's one value), runs flake8 and pylint on
the Python files, and runs mypy in strict mode (`./lint.sh json`, `flake8`, `pylint` or `mypy` for
one; settings in `.flake8`, `.pylintrc` and `mypy.ini`). They aren't tests, but GitHub runs them in
the same `tests` check, after the tests.

## Running only some tests (labels)

Every test has labels, which are pytest markers. `./run_tests.sh` with labels runs only the tests
that have any of them:

- `./run_tests.sh json`: the tests labelled `json`
- `./run_tests.sh json end_to_end`: more than one label runs the tests with any of them
- `./run_tests.sh --labels`: every label and what it covers
- `./run_tests.sh json -- -x -v`: anything after `--` goes to pytest as it is.
  `python3 -m pytest -m "json and not end_to_end"` works too.

Labels are plain pytest markers, listed with what each covers in `pytest.ini` (`markers =`; names
use underscores, as `pytest.mark.<label>` needs). Every test writes its labels out in full: a test
module sets `pytestmark = [pytest.mark.json]`, a test class can set its own `pytestmark`, and a
single test takes `@pytest.mark.<label>`. A new label is a new line in `pytest.ini`.
`--strict-markers` makes a label that isn't listed there an error on a test, and the root
`conftest.py` does the same after `-m`. With no labels, `./run_tests.sh` runs everything, and that
is what GitHub runs; the coverage floor only applies to that full run.
