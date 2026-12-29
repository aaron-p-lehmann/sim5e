"""Tests of tools/time_attacks.py."""

import pytest

import tools.time_attacks

pytestmark = [pytest.mark.timing]


def test_main_prints_the_attacks_per_second(capsys: pytest.CaptureFixture[str]) -> None:
    assert tools.time_attacks.main(["20"]) == 0
    assert "attacks per second (20 attacks)" in capsys.readouterr().out
