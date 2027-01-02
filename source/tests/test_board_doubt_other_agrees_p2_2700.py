"""P2-2700 (lacune 709) : en-tête « Score final … ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en
fin de P2 » alors que le tableau d'équipes importé compte, à la fin de P2, le score lu au tableau (contrôle détaillé P2-2691 :
« la feuille est plutôt à vérifier ») : l'en-tête laissait le doute entre la feuille et la lecture."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
TEAM = {"A": {"buts": 2}, "B": {"buts": 1}, "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 1, "B": 0},
                                                       4: {"A": 0, "B": 0}}}
GAP = ("Fin de P2 : feuille de MT1 Granville 2 – 1 Lille, tableau lu à la fin de P2 (P2 0:00, 200 s de vidéo) "
       "Granville 1–1 Lille — feuille ou lecture du tableau à vérifier (rien n'est corrigé).")
AGREE = ("Fin de P2 : feuille de MT1 Granville 2 – 1 Lille, tableau lu à la fin de P2 (P2 0:00, 200 s de vidéo) "
         "Granville 1–1 Lille — le tableau d'équipes de la 1re mi-temps compte Granville 1 – 1 Lille, comme le tableau lu : "
         "la feuille est plutôt à vérifier (rien n'est corrigé).")


def _patch(monkeypatch, agree=True, team=TEAM):
    seen = []

    def fake(db, match, per, label, halves, source="feuille", other=None):
        seen.append((source, other))
        if source != "feuille":
            return []
        return [AGREE if (other and agree) else GAP]
    monkeypatch.setattr(msr, "_period_sheets_board_checks", fake)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_box_period_goals", lambda db, match, text: ({1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}, True))
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: team)
    monkeypatch.setattr(msr, "_box_goals", lambda db, match: {"A": 2, "B": 1})
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, ev: (ev, ""))
    return seen


def test_team_sheet_agreeing_with_board_named_in_header(monkeypatch):
    seen = _patch(monkeypatch)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2"
        " (le tableau d'équipes compte comme le tableau lu : feuille plutôt en cause)")
    # tableau d'équipes par quarts additionné en mi-temps (MT1 = P1 + P2) pour le contrôle
    assert seen[-1] == ("feuille", {1: {"A": 1, "B": 1}, 2: {"A": 1, "B": 0}})


def test_unchanged_without_agreeing_team_sheet(monkeypatch):
    _patch(monkeypatch, agree=False)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2")
    _patch(monkeypatch, team=None)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2")
