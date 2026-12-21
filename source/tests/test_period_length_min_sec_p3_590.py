"""P3-590 : durée de période écrite « 7 min 30 », « 7'30 », « 7m30s » acceptée (minutes + secondes)."""
import pytest

from analytics.events import parse_period_length


@pytest.mark.parametrize("text, seconds", [
    ("8 min 30", 510), ("7'30", 450), ("7m30", 450), ("7 min 30 s", 450), ("7min30s", 450), ('7\'30"', 450),
    ("8", 480), ("8 min", 480), ("480 s", 480), ("7:00", 420),
])
def test_minutes_and_seconds_written_out(text, seconds):
    assert parse_period_length(text) == seconds


@pytest.mark.parametrize("text", ["7'75", "1 min 30", "30 m 00"])
def test_invalid_or_out_of_range_still_refused(text):
    with pytest.raises(ValueError):
        parse_period_length(text)
