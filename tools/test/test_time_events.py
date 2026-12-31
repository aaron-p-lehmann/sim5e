"""Tests of tools/time_events.py."""

import pytest

import tools.time_events

pytestmark = [pytest.mark.timing]


def test_main_prints_the_attacks_and_squares_per_second(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert tools.time_events.main(["20"]) == 0
    output = capsys.readouterr().out
    assert "attacks per second (20 attacks)" in output
    assert "squares moved per second (20 moves of 6 squares" in output
