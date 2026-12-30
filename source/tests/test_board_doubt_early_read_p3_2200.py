"""P3-2200 (sonde 660 `sonde_deux_fichiers.py --duree 8:00 --chevauchement --feuilles q12 --tableaux ecart`) : vidéo arrêtée à P1 0:20,
tableau d'équipes de P1 (2 – 0) contredit par le tableau de score lu à P1 0:20 (1–1) : l'en-tête disait « tableau d'équipes différent
du tableau de score lu par la vidéo en fin de P1 », alors que la fin de P1 n'est pas lue (le contrôle détaillé le dit)."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
SHEET = {"periodes": {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}}}


def _patch(monkeypatch, notes):
    monkeypatch.setattr(msr, "_period_sheets_board_checks", lambda db, match, per, label, halves, source="feuille": list(notes))
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)


def test_early_read_said_with_its_clock(monkeypatch):
    _patch(monkeypatch, ["P1 (fin de période non lue au tableau) : tableau lu en P1 0:20 (179,8 s de vidéo) Granville 1–1 Lille, "
                         "alors que le tableau d'équipes de P1 compte Granville 2 – 0 Lille jusqu'à la fin de P1 : …"])
    assert msr._final_score_board_doubt(None, MATCH, SHEET, None) == (
        " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en P1 0:20 (fin de P1 non lue)")


def test_half_time_head_kept_and_end_read_unchanged(monkeypatch):
    _patch(monkeypatch, ["P3 (fin de MT2, P4, non lue au tableau) : tableau lu en P3 5:00 (300 s de vidéo) …"])
    assert msr._final_score_board_doubt(None, MATCH, {"mi_temps": {1: {"A": 1, "B": 0}}}, None).endswith(
        "lu par la vidéo en P3 5:00 (fin de MT2, P4, non lue)")
    _patch(monkeypatch, ["Fin de P1 : tableau d'équipes, score de P1 …"])
    assert msr._final_score_board_doubt(None, MATCH, SHEET, None).endswith("lu par la vidéo en fin de P1")
