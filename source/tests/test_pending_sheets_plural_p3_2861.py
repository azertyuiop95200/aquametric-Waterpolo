"""P3-2861 (sonde 726 `sonde_youtube_capture.py --parties 2 --sans-but-lille --feuilles q12 --tableaux mt-ecart --duree 8`) :
« La feuille par joueuse de P1 à P2 compte 1–1, comme le tableau de score lu » pour DEUX feuilles de période reçues en attente
(Q1.csv, Q2.csv) : au pluriel, et dites non additionnées."""
from analytics.app_bridge import _sheet_periods_other

TEAM = {"halves": True, "doc": "tableau", 1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}


def _msg(goals):
    return _sheet_periods_other(2, {"left": 1, "right": 1}, "left", goals, False, 0.0) or ""


def test_pending_quarter_sheets_plural():
    msg = _msg(dict(TEAM, other={1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}}))
    assert ("Les feuilles par joueuse de P1 à P2 reçues (pas encore additionnées) comptent 1–1, comme le tableau de score lu : "
            "le tableau d’équipes est plutôt à vérifier.") in msg
    assert "La feuille par joueuse de P1 à P2 compte" not in msg


def test_team_sheet_as_other_unchanged():
    sheets = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}}
    msg = _msg(dict(sheets, other={1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}}))
    assert "Le tableau d'équipes de P1 à P2 compte 1–1, comme le tableau de score lu : la feuille est plutôt à vérifier." in msg
