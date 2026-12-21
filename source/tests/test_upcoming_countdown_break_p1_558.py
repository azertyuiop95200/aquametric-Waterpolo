"""P1-558 : écrans d'attente et de fin de période mal classés.

(a) « 2ND QUARTER STARTS IN 1:30 », « NEXT … » n'existent pas ici ; « WARM UP 4:00 », « PRE-MATCH 10:00 » : le
    compte à rebours avant la reprise était lu comme le chrono de la période annoncée (période 2 à 1:30 pendant la
    pause → la période 2 de la frise commençait trop tôt) ;
(b) « END Q1 », « FIN DU 2E QT » n'étaient pas reconnus comme écrans de pause (« END OF Q2 » l'était).
"""
import pytest

from services.autonomous_engine import infer_periods
from services.scoreboard_ocr import parse_scoreboard_text


@pytest.mark.parametrize("text", [
    "2ND QUARTER STARTS IN 1:30", "Q3 STARTS IN 0:45", "WARM UP 4:00", "WARM-UP 4:00", "PRE-MATCH 10:00",
    "PRE GAME 5:00", "REPRISE DANS 1:30", "DEBUT DANS 2:00", "ECHAUFFEMENT 3:00",
])
def test_upcoming_countdown_gives_no_period_and_no_clock(text):
    r = parse_scoreboard_text(text)
    assert r["period"] is None and r["clock_seconds"] is None
    assert r["is_break"] is True
    assert r["home_score"] is None


def test_upcoming_screen_with_score_is_a_break_screen():
    r = parse_scoreboard_text("Q3 STARTS IN 1:30 CNM 3-2 GWP")
    assert (r["period"], r["clock_seconds"], r["is_break"]) == (None, None, True)
    assert (r["home_score"], r["away_score"]) == (3, 2)


@pytest.mark.parametrize("text,period", [
    ("END Q1 CNM 1-0 GWP", 1), ("END OF Q2 CNM 3-2 GWP", 2), ("FIN DU 2E QT CNM 3 2 GWP", 2),
    ("END OF 3RD QUARTER CNM 5-4 GWP", 3),
])
def test_end_of_period_screens_are_breaks(text, period):
    r = parse_scoreboard_text(text)
    assert r["is_break"] is True
    assert r["period"] == period


@pytest.mark.parametrize("text", [
    "Q2 3:12 CNM 2-1 GWP", "Q1 7:59 WEEKEND 0 0 GWP", "Q4 0:12 CNM 9-8 GWP", "STADE 1 2:00",
])
def test_live_readings_are_not_breaks(text):
    assert parse_scoreboard_text(text)["is_break"] is False


def test_countdown_before_quarter_does_not_start_period_early():
    rows = [
        {"second": 100.0, **parse_scoreboard_text("Q1 0:05 CNM 1-0 GWP")},
        {"second": 130.0, **parse_scoreboard_text("2ND QUARTER STARTS IN 1:30")},
        {"second": 200.0, **parse_scoreboard_text("2ND QUARTER STARTS IN 0:20")},
        {"second": 240.0, **parse_scoreboard_text("Q2 7:58 CNM 1-0 GWP")},
        {"second": 300.0, **parse_scoreboard_text("Q2 7:00 CNM 1-0 GWP")},
    ]
    periods = {p["period"]: p for p in infer_periods(rows, 400.0)}
    assert periods[2]["start_second"] == 240.0
    assert periods[1]["end_second"] == 100.0
