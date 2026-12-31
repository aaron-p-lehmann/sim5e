# sim5e

An extensible D&D 5e character creator and maintainer, encounter manager and fight simulator.

Plain Python 3. Every code folder is a Python package (it has an `__init__.py`), and everything
runs from this top folder. Code imports by full path (`import tools.json_format`, then
`tools.json_format.dumps(...)`; see STYLE.md), with no changes to Python's import path.

## Layout

The code is split into generic 5e, each campaign, and the program that runs them, so a campaign
can be split into its own module or another one added. Each folder's README says what goes there.

- `base/`: generic D&D 5e and the simulator's mechanics. `datafiles/` holds the JSON that describes
  them (schemas in `datafiles/schemas/`), `lib/` the code that supports those files, `test/` its
  tests.
- `echo/`: the Echo House campaign, laid out the same way as `base/`.
- `app/`: running the program. `bin/` holds the code that runs it, `test/` its tests.
- `tools/`: tools for working on the repo, not part of the simulator. So far it holds
  `json_format.py`, the repo's JSON layout, which `tox -e lint` checks every JSON file against.
- `pyproject.toml`: the project's name, the Python it needs, its packages and its dev tools, and
  the settings of tox, pytest, coverage, pylint and mypy. flake8's are in `.flake8`.
- `STYLE.md`: how the code is written and reviewed. It's the same style as Joseph's other code.

Imports go one way only: `echo/` may use `base/`, `app/` may use both, and `base/` uses neither.
A test folder gets an `__init__.py` with its first test, so two test folders can each have a file
with the same name, such as `test_unit.py`.

## Necessary tools

Python 3.15 and [tox](https://tox.wiki/) (`pip install tox`). tox installs the project, its dev
tools (the `dev` group in `pyproject.toml`: pytest, pytest-cov, flake8, pylint, mypy) and what
builds the classes from the data files (the `build` group), and runs the checks, as `[tool.tox]` in
`pyproject.toml` says. Both checks first build the classes into `generated/`, which is never
checked in (base/docs/design/data_files.md, section 2). The first run installs; later runs reuse the
install. From this folder:

- `tox`: both of the checks below, the same as GitHub's `tests` check. GitHub runs `tox` on every
  push to this repo and on pull requests from forks; a pull request from this repo shows the push
  run for its latest commit (`.github/workflows/tests.yml`).
- `tox -e tests`: every test, with the 90% coverage floor. It runs in two stages: every test but
  the end-to-end ones first, and then, only if they all pass, the tests labelled `end_to_end`,
  which run whole fights and check their results.
- `tox -e lint`: the linters. They check that every JSON file is in `tools/json_format.py`'s layout
  (two-space indents, a coordinate such as `[4, 6]` or a table's row on one line, since each is one
  value), check every data file against its schemas, run flake8 and pylint on the Python files, and
  run mypy in strict mode on them and the classes built from the data files (settings in `.flake8`
  and in `pyproject.toml`). They aren't tests, but GitHub runs them in the same `tests` check.
- `tox -e clean`: take the built classes away.
- `tox exec -e tests -- python -m pytest tools/test/test_json_format.py` (or `-- python -m pylint
  tools`): one command with those tools, without running everything.

## Running only some tests (labels)

Every test has labels, which are pytest markers. pytest's `-m` picks tests by their labels:

- `tox exec -e tests -- python -m pytest -m json`: the tests labelled `json`
- `tox exec -e tests -- python -m pytest -m "json or end_to_end"`: the tests with either label
- `python -m pytest --markers`: every label and what it covers (pytest's own come after ours)

Labels are plain pytest markers, listed with what each covers in `pyproject.toml` (`markers`; names
use underscores, as `pytest.mark.<label>` needs). Every test writes its labels out in full: a test
module sets `pytestmark = [pytest.mark.json]`, a test class can set its own `pytestmark`, and a
single test takes `@pytest.mark.<label>`. A new label is a new line there.
`--strict-markers` makes a label that isn't listed there an error on a test, and the root
`conftest.py` does the same after `-m`. The coverage floor only applies to `tox -e tests`, which
runs everything.
