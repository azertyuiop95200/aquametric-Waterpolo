"""P1-533 : le chrono des tirs / de possession étiqueté (« SHOT 23 », « POSS 18 ») était lu comme un score ou un chrono."""
from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    p = parse_scoreboard_text(text)
    return p["period"], p["clock_seconds"], p["home_score"], p["away_score"]


def test_labeled_shot_clock_is_never_a_score():
    assert _score("SHOT 23 Q3 5:12 4 3") == (3, 312, 4, 3)
    assert _score("Q2 3:10 POSS: 18 2 2") == (2, 190, 2, 2)
    assert _score("SHOTCLOCK 30 P1 8:00 0 0") == (1, 480, 0, 0)
    assert _score("SH0T 23 Q3 5:12 4 3") == (3, 312, 4, 3)  # « O » lu comme zéro par l'OCR


def test_labeled_shot_clock_tenths_are_not_the_period_clock():
    assert _score("SHOT CLOCK 9.4 P4 HOME 5 AWAY 6") == (4, None, 5, 6)
    assert _score("SHOT 19.4 P4 HOME 5 AWAY 6")[1] is None


def test_unlabeled_numbers_and_team_abbreviations_unchanged():
    assert _score("SC 3 P1 7:15 2 CNM") == (1, 435, 3, 2)
    assert _score("P2 6:30 10 9") == (2, 390, 10, 9)
