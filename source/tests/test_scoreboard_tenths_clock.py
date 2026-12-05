"""Chrono de dernière minute avec dixièmes : jamais lu comme un score (P1-117)."""
from services.scoreboard_ocr import parse_scoreboard_text


def test_tenths_after_minutes_are_not_a_score():
    row = parse_scoreboard_text("Q4 0:45.3 2 3")
    assert (row["period"], row["clock_seconds"]) == (4, 45)
    assert (row["home_score"], row["away_score"]) == (2, 3)


def test_sub_minute_clock_is_parsed_and_removed_from_scores():
    for text in ("Q4 45.3 7 6", "7 Q4 45,3 6"):
        row = parse_scoreboard_text(text)
        assert row["clock_seconds"] == 45
        assert (row["home_score"], row["away_score"]) == (7, 6)


def test_regular_scoreboards_unchanged():
    row = parse_scoreboard_text("CNM 7 - 6 GWP 3RD 2:15")
    assert (row["period"], row["clock_seconds"], row["home_score"], row["away_score"]) == (3, 135, 7, 6)
    assert parse_scoreboard_text("Q1 8:00 0 0")["clock_seconds"] == 480
