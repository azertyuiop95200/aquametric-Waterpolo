"""P3-2211 (sonde 661 `sonde_youtube_capture.py --duree 8 --parties 2 --sans-but-lille --xml --feuilles mt-juste --tableaux ecart`) :
partie 1 du lien capturée seulement sur 0:50 (fin de P1 non lue), tableau d'équipes de P1 (2 – 0) contredit par le tableau de score
lu ensuite en P2 1:30 (1–0) : l'en-tête disait « tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1 »."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
SHEET = {"periodes": {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}}}


def _patch(monkeypatch, notes):
    monkeypatch.setattr(msr, "_period_sheets_board_checks", lambda db, match, per, label, halves, source="feuille": list(notes))
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)


def test_next_period_read_said_with_its_clock(monkeypatch):
    _patch(monkeypatch, ["P1 (fin de période non lue au tableau : pas encore capturée, partie 1 du lien capturée seulement sur "
                         "0:50) : tableau lu ensuite en P2 1:30 (90 s de vidéo) Granville 1–0 Lille, alors que le tableau d'équipes "
                         "de P1 compte Granville 2 – 0 Lille jusqu'à la fin de P1 : …",
                         "Fin de P2 : même écart entre le tableau d'équipes et le tableau de score qu'à la fin de la période "
                         "précédente (aucun écart nouveau)"])
    assert msr._final_score_board_doubt(None, MATCH, SHEET, None) == (
        " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en P2 1:30 (fin de P1 non lue)")


def test_next_period_read_without_capture_note(monkeypatch):
    _patch(monkeypatch, ["P1 (fin de période non lue au tableau) : tableau lu ensuite en P2 6:00 (93,1 s de vidéo) Granville "
                         "1–0 Lille, alors que …"])
    assert msr._final_score_board_doubt(None, MATCH, SHEET, None).endswith("lu par la vidéo en P2 6:00 (fin de P1 non lue)")
