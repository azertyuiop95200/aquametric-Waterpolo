"""P1-552 (sonde réelle du passage 320 : bandeau encadré en bas « Q1 m:ss  CNM h - a GWP  SC nn », chrono de
possession étiqueté « SC » à droite).
Tesseract colle le score aux deux noms d'équipe avec la lettre O pour zéro (« CNMO-OGWP ») : le 0–0 n'était jamais
lu, et « CNMO-1GWP SC 17 » (0–1) donnait un FAUX 1–17 (le chrono de possession pris pour le score adverse)."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    r = parse_scoreboard_text(text)
    return r["home_score"], r["away_score"], r["period"]


@pytest.mark.parametrize("text,expected", [
    ("Q1 7:46 CNMO-OGWP SC 17", (0, 0, 1)),
    ("Q1 7:32 CNMO-OGWP SC 3", (0, 0, 1)),
    ("Q1 7:46 CNMO-1GWP SC 17", (0, 1, 1)),
    ("Q1 7:46 CNM1-OGWP SC 9", (1, 0, 1)),
    ("Q2 4:10 CNMO—-2GWP", (0, 2, 2)),
])
def test_score_glued_to_both_team_names_with_letter_o(text, expected):
    assert _score(text) == expected


def test_digit_only_glued_pair_unchanged():
    assert _score("Q1 5:57 CNM3-—1GWP SC 28") == (3, 1, 1)


@pytest.mark.parametrize("text", ["GOAL-OGWP", "Q1 7:46 GO-OGWP"])
def test_words_with_letter_o_are_not_turned_into_scores(text):
    home, away, _ = _score(text)
    assert (home, away) == (None, None)
