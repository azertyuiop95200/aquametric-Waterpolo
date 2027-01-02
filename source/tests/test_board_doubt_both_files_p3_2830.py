"""P3-2830 (sonde 723) : feuilles par joueuse de période ET tableau d'équipes importés comptent tous deux Granville 2 – 0 Lille en P1,
le tableau de score lu par la vidéo 1–0 en fin de P1 : l'en-tête « Score final 3 – 1 (…, même score ; à vérifier : feuille de P1
différente du tableau de score lu … » ne nommait que la feuille, alors que le tableau d'équipes contredit la lecture de la même façon."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
BOX = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
GAP = ("Fin de P1 : feuille de P1 Granville 2 – 0 Lille, tableau lu à la fin de P1 (P1 0:00, 207,8 s de vidéo) "
       "Granville 1–0 Lille — feuille ou lecture du tableau à vérifier (rien n'est corrigé).")
TGAP = ("Fin de P1 : tableau d'équipes, score de P1 Granville 2 – 0 Lille, tableau de score lu à la fin de P1 (P1 0:00, "
        "207,8 s de vidéo) Granville 1–0 Lille — tableau d'équipes ou lecture du tableau de score à vérifier (rien n'est corrigé).")


def _team(p1):
    return {"A": {"buts": 3}, "B": {"buts": 1},
            "periodes": {1: p1, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}


def _patch(monkeypatch, team):
    def fake(db, match, per, label, halves, source="feuille", other=None):
        return [TGAP if source == "tableau" else GAP]
    monkeypatch.setattr(msr, "_period_sheets_board_checks", fake)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_box_partial_scope", lambda db, match: "")
    monkeypatch.setattr(msr, "_box_period_goals", lambda db, match, text: (BOX, False))
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: team)
    monkeypatch.setattr(msr, "_box_goals", lambda db, match: {"A": 3, "B": 1})
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, ev: (ev, ""))


def test_both_files_named_when_they_count_the_same(monkeypatch):
    team = _team({"A": 2, "B": 0})
    _patch(monkeypatch, team)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de P1 et tableau d'équipes (même score jusqu'à P1) différents du tableau de score lu par la "
        "vidéo en fin de P1")
    assert msr._final_score_board_doubt(None, MATCH, team, None) == (
        " ; à vérifier : tableau d'équipes et feuilles par joueuse (même score jusqu'à P1) différents du tableau de score lu par "
        "la vidéo en fin de P1")


def test_unchanged_when_other_file_differs_or_is_absent(monkeypatch):
    _patch(monkeypatch, _team({"A": 1, "B": 0}))
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]).startswith(
        " ; à vérifier : feuille de P1 différente du tableau de score lu par la vidéo en fin de P1")
    _patch(monkeypatch, None)
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]) == (
        " ; à vérifier : feuille de P1 différente du tableau de score lu par la vidéo en fin de P1")
