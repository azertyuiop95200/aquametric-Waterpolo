"""P1-557 : décompte de temps mort / revue vidéo lu comme chrono de période, temps morts restants lus comme score.

Sonde OCR Tesseract réelle (bandeaux rendus, fond sombre et clair) : 4/16 lectures justes avant, 16/16 après.
"""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"]


@pytest.mark.parametrize("text", [
    "TIMEOUT CNM 1:00", "TIME OUT GWP 0:45", "TEMPS MORT CNM 0:30", "TO CNM 0:58", "VAR REVIEW 0:30",
    "TIME-OUT GWP :45", "CHALLENGE CNM 0:20",
])
def test_timeout_banner_alone_gives_no_game_clock(text):
    assert _key(text) == (None, None, None, None)


@pytest.mark.parametrize("text,expected", [
    ("Q2 3:12 CNM 2-1 GWP TIMEOUT 0:52", (2, 192, 2, 1)),
    ("Q2 3:12 CNM 2-1GWP TIMEOUT 0:52", (2, 192, 2, 1)),
    ("TIMEOUT CNM 0:45 Q2 3:12 CNM 2-1 GWP", (2, 192, 2, 1)),
    ("Q3 4:05 CNM 5 - 4 GWP TEMPS MORT 0:30", (3, 245, 5, 4)),
    ("TIMEOUT 0:41 Q4 1:30 CNM 7-6 GWP", (4, 90, 7, 6)),
])
def test_timeout_countdown_never_replaces_period_clock(text, expected):
    assert _key(text) == expected


def test_team_timeout_counter_before_score_is_not_home_score():
    # Avant : 2–2 fabriqué (compteur de temps morts « CNM 2 » lu comme score à domicile).
    assert _key("TIMEOUT CNM 2 Q2 3:12 CNM 2 1 GWP") == (2, 192, 2, 1)
    assert _key("TIMEOUTS LEFT CNM 1 Q3 4:00 CNM 5-4 GWP") == (3, 240, 5, 4)


@pytest.mark.parametrize("text,expected", [
    ("Q4 1:30 CNM 2 1 GWP", (4, 90, 2, 1)),
    ("TIMEOUT Q4 1:30 CNM 2 1 GWP", (4, 90, 2, 1)),  # période après le libellé : vrai chrono gardé
    ("TIMEOUT CNM 2 1 GWP Q2 3:12", (2, 192, 2, 1)),  # disposition ambiguë : comportement historique
    ("Q1 7:59 TOULOUSE 0 0 GWP", (1, 479, 0, 0)),     # nom d'équipe commençant par « TO »
    ("TIMEOUT 45 Q2 3:12 CNM 2 1 GWP", (2, 192, 2, 1)),
])
def test_real_clock_and_scores_unchanged(text, expected):
    assert _key(text) == expected
