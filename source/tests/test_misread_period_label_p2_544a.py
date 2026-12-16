"""P2-544 (a) : « Q1 » mal lu par Tesseract juste devant le chrono (« a1 5:37 », « QI 5:40 », « Q| 5:40 »).

Avant : période inconnue et le « 1 » du libellé lu comme un score (« er a1 5:37 icwe 1 » → faux 1–1). Maintenant :
période 1, et score retenu seulement avec exactement deux nombres isolés (« … icwe 1 9! » ne devient jamais 1–9,
essai annulé au passage 316)."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _read(text):
    p = parse_scoreboard_text(text)
    return p["period"], p["clock_seconds"], p["home_score"], p["away_score"]


@pytest.mark.parametrize("text", ["CNM 2 a1 5:40 Gwe 1", "CNM 2 QI 5:40 GWP 1", "CNM 2 Q| 5:40 GWP 1",
                                  "CNM 2 @1 5:40 GWP 1", "CNM 2 Ql 5:40 GWP 1"])
def test_misread_q1_before_clock_is_period_one(text):
    assert _read(text) == (1, 340, 2, 1)


def test_misread_q1_is_never_a_score():
    assert _read("er a1 5:37 icwe 1") == (1, 337, None, None)


def test_stray_glued_number_never_becomes_a_score():
    assert _read("er “a1 5:37 icwe 1 9! >") == (1, 337, None, None)


def test_three_numbers_after_misread_label_are_not_guessed():
    assert _read("HOME 3 a1 4:00 AWAY 2 1")[2:] == (None, None)


def test_real_period_label_wins_and_reading_is_unchanged():
    assert _read("A1 3 Q3 5:00 2")[0] == 3
    assert _read("Q1 5:40 2 1") == (1, 340, 2, 1)
    assert _read("QT 3:22 2 1") == (None, 202, 2, 1)


def test_league_name_serie_a1_is_not_a_period():
    assert _read("SERIE A1 5:40 2 1")[0] is None
