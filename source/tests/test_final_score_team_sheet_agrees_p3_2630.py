"""P3-2630 (sonde 703 `sonde_un_fichier_pause.py --pause-board blank --tm-exclusion --feuilles mt-ecart --tableaux ecart --xlsx
classeur --sans-colonne-equipe`) : feuilles par joueuse 3 – 1 et tableau d'équipes du match entier 3 – 1 : l'en-tête disait
« Score final 3 – 1 (feuille par joueuse importée ; à vérifier : tableau d'équipes différent du tableau de score lu … ) » — la
source ne citait pas le tableau d'équipes, qui confirme pourtant le score et dont parle la réserve."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")


def _patch(monkeypatch, team):
    rows = [{"equipe": "A", "buts": 3}, {"equipe": "B", "buts": 1}]
    monkeypatch.setattr(msr, "_box_rows", lambda db, match: rows)
    monkeypatch.setattr(msr, "_box_period_note", lambda db, match: "")
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: team)
    monkeypatch.setattr(msr, "_is_video_journal_box", lambda db, match: False)
    monkeypatch.setattr(msr, "_is_video_journal_team_sheet", lambda db, match: False)
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, ev: (ev, ""))
    monkeypatch.setattr(msr, "_box_goals", lambda db, match: {"A": 3, "B": 1})
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: None)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_final_score_board_doubt", lambda db, match, sheet, rows: "")


def test_team_sheet_same_score_named(monkeypatch):
    _patch(monkeypatch, {"A": {"buts": 3}, "B": {"buts": 1}})
    assert msr._imported_final_score(None, MATCH) == (
        "3 – 1 (feuille par joueuse importée et tableau d'équipes importé, même score)")


def test_without_team_sheet_unchanged(monkeypatch):
    _patch(monkeypatch, None)
    assert msr._imported_final_score(None, MATCH) == "3 – 1 (feuille par joueuse importée)"
