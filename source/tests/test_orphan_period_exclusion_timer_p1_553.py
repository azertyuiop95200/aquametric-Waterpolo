"""P1-553 : sonde réelle « score en haut à gauche sur deux lignes + bandeau d'exclusion en bas ».

(a) « CNM 3 Qt 5:31 » (Q1 dont le 1 est mal lu, bandeau en deux lignes lu d'un bloc) donnait une fausse période 3 ;
(b) le décompte d'exclusion « EXCL CNM #7 0:07 » était lu comme le chrono de la période.
"""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


@pytest.mark.parametrize("text", ["CNM 3 Qt 5:31", "CNM 3 Q 5:31", "CNM 3 QT 5:31"])
def test_score_digit_before_orphan_period_label_is_not_a_period(text):
    parsed = parse_scoreboard_text(text)
    assert parsed["period"] is None
    assert parsed["clock_seconds"] == 331
    assert parsed["home_score"] is None


def test_two_line_scoreboard_with_orphan_label_keeps_score_without_fake_period():
    parsed = parse_scoreboard_text("CNM 2 GWP 1 QT 5:31")
    assert parsed["period"] is None
    assert (parsed["home_score"], parsed["away_score"]) == (2, 1)


@pytest.mark.parametrize("text,period", [
    ("3RD QTR 5:31 CNM 2 - 1 GWP", 3),
    ("3Q 5:31 CNM 2 1 GWP", 3),
    ("Q3 5:31 CNM 2 - 1 GWP", 3),
    ("CNM 2 GWP 1 Q3 5:31", 3),
    ("2 QT 3:22", 2),
])
def test_real_period_labels_unchanged(text, period):
    assert parse_scoreboard_text(text)["period"] == period


@pytest.mark.parametrize("text", ["EXCL CNM #7 0:07", "EXCL CNM #7  0:04 RK", "EXCLUSION GWP 0:15", "EJECTION #4 :12"])
def test_exclusion_banner_alone_is_not_a_game_clock(text):
    parsed = parse_scoreboard_text(text)
    assert parsed["clock_seconds"] is None
    assert parsed["home_score"] is None and parsed["period"] is None


@pytest.mark.parametrize("text,clock", [
    ("Q1 5:31 CNM 2 - 1 GWP EXCL 0:15", 331),
    ("Q3 0:25 CNM 2-1 GWP EXCL 0:19", 25),
    ("KICK OUT #3 0:20 Q4 2:00 A 1 - 2 B", 120),
])
def test_exclusion_timer_never_replaces_the_period_clock(text, clock):
    parsed = parse_scoreboard_text(text)
    assert parsed["clock_seconds"] == clock
    assert parsed["home_score"] is not None


def test_penalty_word_without_timer_keeps_score():
    parsed = parse_scoreboard_text("PENALTY CNM 3-2 GWP Q2 4:00")
    assert (parsed["period"], parsed["clock_seconds"], parsed["home_score"], parsed["away_score"]) == (2, 240, 3, 2)
