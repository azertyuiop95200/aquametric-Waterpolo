"""P3-1830 : réserve de l'en-tête « à vérifier : feuilles différentes du tableau de score lu par la vidéo en fin de P2 » au pluriel
alors qu'un seul fichier (feuille par joueuse de MT1) est en cause (lacune 622). Maintenant « feuille de MT1 différente … »."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")


def _patch(monkeypatch, notes, per, halves):
    monkeypatch.setattr(msr, "_period_sheets_board_checks", lambda db, match, p, label, h, source="feuille": list(notes))
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_box_period_goals", lambda db, match, text: (per, halves))


def test_half_sheet_alone_in_cause_is_singular(monkeypatch):
    _patch(monkeypatch, ["Fin de P2 : feuille de MT1 …"], {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}, True)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2")


def test_quarter_sheet_p1_alone_is_singular(monkeypatch):
    _patch(monkeypatch, ["Fin de P1 : feuille de P1 …"], {1: {"A": 2, "B": 0}}, False)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de P1 différente du tableau de score lu par la vidéo en fin de P1")


def test_cumulated_sheets_stay_plural(monkeypatch):
    _patch(monkeypatch, ["Fin de P4 : feuilles de MT1 + MT2 …"], {1: {"A": 2, "B": 1}, 2: {"A": 1, "B": 0}}, True)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuilles différentes du tableau de score lu par la vidéo en fin de P4")
    _patch(monkeypatch, ["Fin de P2 : feuilles de P1, P2 …"], {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}}, False)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]).startswith(" ; à vérifier : feuilles différentes")
