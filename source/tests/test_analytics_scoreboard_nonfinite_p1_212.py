"""P1-212 : lectures du tableau non finies (JSON « NaN » / « Infinity ») écartées au lieu de planter ou fausser le tri."""
from analytics.scoreboard_clock import clock_at, usable_readings


def test_infinite_period_is_skipped():
    obs = [{'second': 1, 'period': float('inf'), 'clock_seconds': 300},
           {'second': 10, 'period': 1, 'clock_seconds': 400}]
    assert usable_readings(obs) == [(10.0, 1, 400)]


def test_nan_second_and_confidence_are_skipped():
    obs = [{'second': float('nan'), 'period': 1, 'clock_seconds': 300},
           {'second': 5, 'period': 1, 'clock_seconds': 300, 'ocr_confidence': float('nan')},
           {'second': 10, 'period': 1, 'clock_seconds': 400},
           {'second': 12, 'period': 1, 'clock_seconds': 398}]
    readings = usable_readings(obs)
    assert readings == [(10.0, 1, 400), (12.0, 1, 398)]
    period, clock, _ = clock_at(11, readings)
    assert period == 1 and clock is not None
