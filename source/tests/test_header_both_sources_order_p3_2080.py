"""P3-2080 (sonde 648 `sonde_un_fichier_pause.py --pause 30 --pause-board frozen --tableaux mt-ecart --feuilles q3
--reimport-after-parts --q3-codage`) : en-tête « Score final 3 – 2 (tableau d'équipes importé ; à vérifier : tableau d'équipes
différent du tableau de score lu par la vidéo en fin de P2 et feuille par joueuse ; le tableau d'équipes importé seul dit
3 – 1) » : « et feuille par joueuse » (score pris dans les deux fichiers) venait derrière la réserve du tableau de score.
Il complète maintenant la source : « (tableau d'équipes importé et feuille par joueuse ; à vérifier : … ; le tableau
d'équipes importé seul dit 3 – 1) »."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")


def _patch(monkeypatch, board):
    rows = [{"equipe": "A", "buts": 2}, {"equipe": "B", "buts": 2}]
    monkeypatch.setattr(msr, "_box_rows", lambda db, match: rows)
    monkeypatch.setattr(msr, "_box_period_note", lambda db, match: "")
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: {"A": {"buts": 3}, "B": {"buts": 1}})
    monkeypatch.setattr(msr, "_is_video_journal_box", lambda db, match: False)
    monkeypatch.setattr(msr, "_is_video_journal_team_sheet", lambda db, match: False)
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, ev: (ev, ""))
    monkeypatch.setattr(msr, "_box_goals", lambda db, match: {"A": 3, "B": 2})
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: None)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_final_score_board_doubt", lambda db, match, sheet, rows: board)


def test_both_sources_named_before_the_doubts(monkeypatch):
    _patch(monkeypatch, " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P2")
    assert msr._imported_final_score(None, MATCH) == (
        "3 – 2 (tableau d'équipes importé et feuille par joueuse ; à vérifier : tableau d'équipes différent du tableau de "
        "score lu par la vidéo en fin de P2 ; le tableau d'équipes importé seul dit 3 – 1, la feuille par joueuse seule 2 – 2)")


def test_both_sources_without_board_doubt_unchanged(monkeypatch):
    _patch(monkeypatch, "")
    assert msr._imported_final_score(None, MATCH) == (
        "3 – 2 (tableau d'équipes importé et feuille par joueuse ; à vérifier : le tableau d'équipes importé seul dit 3 – 1, la feuille par joueuse seule 2 – 2)")
