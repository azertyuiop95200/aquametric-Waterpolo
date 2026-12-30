"""P3-1910 : score final de la feuille par joueuse (feuilles de MI-TEMPS, fin de MT1 non lue : aucun contrôle possible) et tableau
d'équipes de PÉRIODE importé au même total, qui contredit le tableau de score lu par la vidéo (sonde 631
`sonde_deux_fichiers.py --chevauchement --chevauchement-variante seul2 --feuilles mt-ecart --tableaux ecart` : tableau d'équipes de
P1 2–0, tableau lu 1–1 en P1) : l'en-tête « Score final 3 – 1 (feuille par joueuse importée) » le taisait (dit seulement en bas de
la page Statistiques)."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
TEAM = {"A": {"buts": 3}, "B": {"buts": 1}, "periodes": {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0},
                                                       4: {"A": 0, "B": 0}}}
BOARD_P1 = "P1 (fin de période non lue au tableau) : tableau lu en P1 0:20 … Lille a déjà plus de buts …"


def _patch(monkeypatch, team=TEAM, goals=None, scope=""):
    seen = []

    def fake(db, match, per, label, halves, source="feuille"):
        seen.append(source)
        return [BOARD_P1] if source == "tableau" else []
    monkeypatch.setattr(msr, "_period_sheets_board_checks", fake)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_box_period_goals", lambda db, match, text: ({1: {"A": 3, "B": 1}}, True))
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: team)
    monkeypatch.setattr(msr, "_box_goals", lambda db, match: goals or {"A": 3, "B": 1})
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, ev: (ev, scope))
    return seen


def test_team_sheet_of_same_total_contradicts_board(monkeypatch):
    seen = _patch(monkeypatch)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (  # P3-2200 : lecture avant la fin de P1
        " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en P1 0:20 (fin de P1 non lue)")
    assert seen == ["feuille", "tableau"]


def test_nothing_when_totals_differ_or_team_sheet_partial_or_absent(monkeypatch):
    _patch(monkeypatch, goals={"A": 3, "B": 2})
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == ""
    _patch(monkeypatch, scope="P3, P4 manquantes")
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == ""
    _patch(monkeypatch, team=None)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == ""


def test_player_sheet_gap_kept_first(monkeypatch):
    seen = _patch(monkeypatch)

    def fake(db, match, per, label, halves, source="feuille"):
        seen.append(source)
        return ["Fin de P2 : feuilles …"] if source == "feuille" else [BOARD_P1]
    monkeypatch.setattr(msr, "_period_sheets_board_checks", fake)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2")
    assert "tableau" not in seen
