"""P3-1920 (sonde 632) : en-tête d'un codage partiel « 3 – 2 score codé partiel : période 4 non codée · score final 3 – 1
(tableau d'équipes importé ; à vérifier : tableau d'équipes différent du tableau de score lu … en fin de P2) » : le score final
importé compte MOINS de buts pour Lille que les seules périodes codées — impossible (un score ne redescend pas), sans réserve
dans l'en-tête (mi-temps MT2 codée en partie : la comparaison P3-1790 ne se fait pas). Rien n'est corrigé."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import analytics.events as ev
import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")


def _goal(team, period):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period}


# 3 – 2 codé en P1–P3, P4 non codée (sonde 632)
CODED = [_goal("A", 1), _goal("B", 2), _goal("A", 2), _goal("A", 3), _goal("B", 3)]


def _patch(monkeypatch, events=CODED):
    monkeypatch.setattr(msr, "_coding", lambda db, mid: SimpleNamespace(csv_text="x", team_a="", team_b=""))
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (480, None))
    monkeypatch.setattr(ev, "load_events", lambda text, period_s=None, overtime_s=None: (list(events), []))


def test_below_coded_doubt(monkeypatch):
    _patch(monkeypatch)
    assert msr._final_score_below_coded_doubt(None, MATCH, {"A": 3, "B": 1}) == (
        " ; à vérifier : le score codé, même partiel (3 – 2), compte déjà plus de buts que ce score final pour Lille "
        "(2 codés, 1 dans ce score) — but codé en trop ou mal attribué, ou fichier importé faux (un score ne redescend pas)")
    # score final au moins égal au codage pour chaque équipe : rien
    assert msr._final_score_below_coded_doubt(None, MATCH, {"A": 3, "B": 2}) == ""
    assert msr._final_score_below_coded_doubt(None, MATCH, {"A": 5, "B": 4}) == ""
    # buts inconnus, aucun tir codé : rien
    assert msr._final_score_below_coded_doubt(None, MATCH, {"A": 3, "B": None}) == ""
    _patch(monkeypatch, events=[{"type": "faute", "equipe": "A", "periode": 1}])
    assert msr._final_score_below_coded_doubt(None, MATCH, {"A": 0, "B": 0}) == ""


def test_header_uses_it_instead_of_uncoded_gap(monkeypatch):
    _patch(monkeypatch)
    sheet = {"mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}, "A": {"buts": 3}, "B": {"buts": 1}}
    monkeypatch.setattr(msr, "_box_rows", lambda db, match: [])
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: sheet)
    monkeypatch.setattr(msr, "_is_video_journal_box", lambda db, match: False)
    monkeypatch.setattr(msr, "_is_video_journal_team_sheet", lambda db, match: False)
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, e: (e, ""))
    monkeypatch.setattr(msr.team_sheet_mod, "score", lambda s: "3 – 1")
    monkeypatch.setattr(msr, "_final_score_board_doubt",
                        lambda db, match, sh, rows: " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P2")
    monkeypatch.setattr(msr, "_final_score_uncoded_gap_doubt", lambda *a, **k: " ; à vérifier : NE DOIT PAS APPARAÎTRE")
    assert msr._imported_final_score(None, MATCH) == (
        "3 – 1 (tableau d'équipes importé ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin "
        "de P2 ; le score codé, même partiel (3 – 2), compte déjà plus de buts que ce score final pour Lille (2 codés, 1 dans ce "
        "score) — but codé en trop ou mal attribué, ou fichier importé faux (un score ne redescend pas))")
