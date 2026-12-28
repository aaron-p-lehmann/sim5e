"""pytest setup for the whole repo (python3 -m pytest, or `tox -e tests`).

- The repo root is on the import path (pythonpath in pyproject.toml), so tests import the
  packages: import tools.json_format.
- The test labels are the markers listed in pyproject.toml. --strict-markers there makes a
  misspelt one on a test an error, and this file makes a misspelt one after -m an error too
  (pytest would just run nothing).
- A run whose labels pick no tests passes (pytest itself fails it), so `tox -e tests` can run a
  stage that has no tests yet, such as the end_to_end one.
"""

import re

import pytest


def pytest_configure(config: pytest.Config) -> None:
    known = {line.split(":")[0].split("(")[0].strip() for line in config.getini("markers")}
    words = set(re.findall(r"[\w-]+", config.option.markexpr or "")) - {"and", "or", "not"}
    unknown = words - known
    if unknown:
        raise pytest.UsageError(
            f"Unknown test label(s) in -m: {', '.join(sorted(unknown))}. Run python3 -m pytest"
            " --markers for the list."
        )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        session.exitstatus = pytest.ExitCode.OK
