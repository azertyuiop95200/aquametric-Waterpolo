"""P1-535 : libellés de période en toutes lettres (« PERIOD 2 », « QUART 2 », « 2E PERIODE »), prolongation (« OT1 »)
et numéro de bonnet (« #7 ») étaient lus comme des scores ; « END OF Q1 » / « END OF 1ST QUARTER » n'étaient pas vus
comme des pauses."""
from services.autonomous_engine import _status_kind
from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    p = parse_scoreboard_text(text)
    return p["period"], p["clock_seconds"], p["home_score"], p["away_score"]


def test_spelled_out_period_label_is_not_a_score():
    assert _score("PERIOD 2 3 2 4:12") == (2, 252, 3, 2)
    assert _score("PERIOD2 3 2 4:12") == (2, 252, 3, 2)
    assert _score("QUART 2 4:12 3 2") == (2, 252, 3, 2)
    assert _score("QUARTER 3 4:12 3 2") == (3, 252, 3, 2)
    assert _score("2E PERIODE 4:12 3 2") == (2, 252, 3, 2)
    assert _score("3ÈME PÉRIODE 4:12 3 2") == (3, 252, 3, 2)
    assert _score("PÉRIODE 4 0:45 8 7") == (4, 45, 8, 7)


def test_overtime_label_is_not_a_score():
    p, clock, home, away = _score("OT1 2:00 10 10")
    assert (clock, home, away) == (120, 10, 10)
    assert p is None  # prolongation : jamais une des 4 périodes
    assert _score("OT 2 2:00 11 10")[2:] == (11, 10)


def test_cap_number_is_not_a_score():
    assert _score("EXCLUSION #7 Q2 4:12 3 2") == (2, 252, 3, 2)
    assert _score("GOAL # 12 Q3 5:00 4 3") == (3, 300, 4, 3)


def test_end_of_period_banners_are_breaks():
    for text in ("END OF Q1 GRANVILLE 3 CNM 2", "END OF 1ST QUARTER 3 - 2", "END OF THE 2ND PERIOD 5 4",
                 "END OF PERIOD 3 7 6", "FIN DU 1ER QUART 3 2", "FIN DE LA 2E PÉRIODE 5 4", "MI-TEMPS 5 4"):
        assert parse_scoreboard_text(text)["is_break"], text
        assert _status_kind({"normalized_text": text}) == "break", text


def test_unchanged_readings():
    assert _score("Q3 5:12 10 9") == (3, 312, 10, 9)
    assert _score("4th 7:59 21 3") == (4, 479, 21, 3)
    assert _score("GRANVILLE 3 2 CNM Q2 8:00") == (2, 480, 3, 2)
    assert not parse_scoreboard_text("Q2 4:12 3 2 CNM OTTAWA")["is_break"]
    assert _score("Q2 4:12 3 2 CNM OTTAWA") == (2, 252, 3, 2)
