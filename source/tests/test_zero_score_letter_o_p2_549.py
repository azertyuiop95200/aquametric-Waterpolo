"""P2-549 (sonde réelle du passage 318 : score au centre du bandeau, période + chrono en haut à gauche, chrono de
possession en haut à droite).
(a) « CNM O-—O GWP » / « O-O » : le 0–0 initial lu avec la lettre O collée au tiret n'était jamais retenu → aucune
    lecture avant le premier but, premier but du match perdu (4 buts sur 5).
(b) « O1 6:15 CNM 2-1 GWP » (Q1 mal lu « O1 ») donnait un score INVERSÉ 1–2 ; « QO1 » faisait perdre la période."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    r = parse_scoreboard_text(text)
    return r["home_score"], r["away_score"], r["period"], r["clock_seconds"]


@pytest.mark.parametrize("text", ["Q1 8:00 CNM O-—O GWP", "Q1 7:34 CNM O-O GWP", "Q1 7:47 CNM o–0 GWP"])
def test_zero_zero_with_letter_o_is_read(text):
    home, away, period, clock = _score(text)
    assert (home, away, period) == (0, 0, 1)
    assert clock is not None


def test_mixed_letter_o_in_score_pair():
    assert _score("Q1 7:21 CNM 1—0O GWP")[:3] == (1, 0, 1)
    assert _score("Q2 5:00 CNM 1O-9 GWP")[:3] == (10, 9, 2)


@pytest.mark.parametrize("text,expected", [
    ("O1 6:15 CNM 2-1 GWP", (2, 1, 1, 375)),
    ("01 6:15 CNM 2-1 GWP", (2, 1, 1, 375)),
    ("QO1 6:55 CNM 1-1 GWP", (1, 1, 1, 415)),
])
def test_misread_q1_with_letter_o_is_a_period_never_a_score(text, expected):
    assert _score(text) == expected


def test_words_with_o_are_untouched():
    # « GO-O » n'est pas un score : seules des paires purement chiffres / O sont converties.
    r = parse_scoreboard_text("Q3 5:00 GO-O 3 2")
    assert (r["home_score"], r["away_score"]) == (3, 2)


def test_misread_o1_keeps_strict_two_clean_numbers_rule():
    # Lecture douteuse : sans exactement deux nombres propres, aucun score n'est deviné.
    r = parse_scoreboard_text("O1 6:15 CNM 2 GWP 1 9!")
    assert r["home_score"] is None and r["away_score"] is None
