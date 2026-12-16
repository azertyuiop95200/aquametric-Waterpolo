"""P1-537 : chrono à l'apostrophe (« 4'12 », bandeaux européens), période « 2/4 » et « 1ER QT » lus comme des scores."""
from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    p = parse_scoreboard_text(text)
    return p["period"], p["clock_seconds"], p["home_score"], p["away_score"]


def test_apostrophe_clock_is_a_clock_not_a_score():
    assert _score("Q2 4'12 3 2") == (2, 252, 3, 2)
    assert _score("Q2 4’12 3 2") == (2, 252, 3, 2)
    assert _score("Q2 4'12'' 3 2") == (2, 252, 3, 2)
    assert _score("Q4 0'45\" 10 9") == (4, 45, 10, 9)


def test_period_out_of_four_is_not_a_score():
    assert _score("2/4 4:12 3 2") == (2, 252, 3, 2)
    assert _score("PERIOD 2/4 4:12 3 2") == (2, 252, 3, 2)
    assert _score("3 / 4 4:12 7 6") == (3, 252, 7, 6)


def test_abbreviated_quarter_is_not_a_score():
    assert _score("1ER QT 4:12 3 2") == (1, 252, 3, 2)
    assert _score("QT 3 4:12 3 2") == (3, 252, 3, 2)
    assert _score("3RD QTR 4:12 3 2") == (3, 252, 3, 2)


def test_unchanged():
    assert _score("Q2 4:12 13 12") == (2, 252, 13, 12)
    assert _score("CNM 3 : 2 GWP Q2 4:12") == (2, 252, 3, 2)
    assert _score("Q2 0:45.3 3 2") == (2, 45, 3, 2)
