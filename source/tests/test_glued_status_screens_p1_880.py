"""P1-880 : lectures RÉELLES de RapidOCR (texte rendu par OpenCV) sur les écrans de pause, de fin et de ralenti : mots collés
et « O » lu zéro. Avant : pause ou ralenti pris pour du jeu, score de l'écran perdu (but à la sirène finale sans trace)."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _read(text):
    p = parse_scoreboard_text(text)
    return p["home_score"], p["away_score"], p["period"], p["is_break"], p["is_final"], p["is_replay"]


@pytest.mark.parametrize("text,score,period", [
    ("END 0F Q4 11-5", (11, 5), 4), ("END 0FQ411-5", (11, 5), 4), ("END0FQ13-2", (3, 2), 1),
    ("END 0FQ3 R0UEN8- 7 NICE", (8, 7), 3), ("ROUEN 8 - 7 NICE END 0F Q3", (8, 7), 3),
    ("FIN DUQ13-2", (3, 2), 1), ("FINDUQ13-2", (3, 2), 1), ("HALF TIME R0UEN 6 - 4 NICE", (6, 4), None),
])
def test_break_screens(text, score, period):
    assert _read(text) == (*score, period, True, False, False)


@pytest.mark.parametrize("text", ["FINAL11-5", "FINAL R0UEN 11 - 5 NICE", "FIN DU MATCH R0UEN 11 - 5 NICE"])
def test_final_screens(text):
    assert _read(text) == (11, 5, None, False, True, False)


@pytest.mark.parametrize("text", ["REPLAYR0UEN3-2NICEQ14:41", "ROUEN 3 - 2 NICE Q1 4:41REPLAY"])
def test_glued_replay_label(text):
    assert _read(text) == (3, 2, 1, False, False, True)


def test_nothing_else_becomes_a_status_or_a_score():
    assert _read("ESP 8 - 7 FIN Q3 4:12") == (8, 7, 3, False, False, False)  # la Finlande
    assert _read("FIN Q38-7") == (8, 7, 3, False, False, False)
    assert _read("Q13-20")[:2] == (None, None)  # peut-être le chrono 3:20
    assert not parse_scoreboard_text("FINAL 4 CNM 3-2 GWP Q2 4:12")["is_final"]
    assert _read("CNM0GWP2 Q1 4:12")[3:] == (False, False, False)
