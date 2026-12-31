"""P3-2292 (sonde 669 `sonde_deux_fichiers.py --duree 8:00 --chevauchement --chevauchement-variante chrono --sans-chrono --dater
--feuilles juste --tableaux mt-ecart`) : score final pris au tableau d'équipes de MI-TEMPS (MT1 3–1, non contredit : fin de MT1
non lue), feuille par joueuse de PÉRIODE de P1 (Lille 0) contredite par le tableau de score lu en P1 0:20 (1–1) : l'en-tête
« Score final 3 – 1 (tableau d'équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : 2 – 1) » le
taisait (dit seulement en bas de la page Statistiques). Cas inverse de P3-1910."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
TEAM = {"A": {"buts": 3}, "B": {"buts": 1}, "mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}}
BOARD_P1 = "P1 (fin de période non lue au tableau) : tableau lu en P1 0:20 … Lille a déjà plus de buts …"


def _patch(monkeypatch, box=True, sheet_gap=True, team_gap=False):
    seen = []

    def fake(db, match, per, label, halves, source="feuille"):
        seen.append(source)
        if source == "tableau":
            return [BOARD_P1] if team_gap else []
        return [BOARD_P1] if sheet_gap else []
    monkeypatch.setattr(msr, "_period_sheets_board_checks", fake)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x") if box else None)
    monkeypatch.setattr(msr, "_box_period_goals",
                        lambda db, match, text: ({1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}, False))
    return seen


def test_player_sheet_of_p1_contradicts_board_when_team_sheet_gives_the_score(monkeypatch):
    seen = _patch(monkeypatch)
    assert msr._final_score_board_doubt(None, MATCH, TEAM, None) == (
        " ; à vérifier : feuille de P1 différente du tableau de score lu par la vidéo en P1 0:20 (fin de P1 non lue)")
    assert seen == ["tableau", "feuille"]


def test_team_sheet_gap_kept_first_and_nothing_without_player_sheet_gap(monkeypatch):
    seen = _patch(monkeypatch, team_gap=True)
    assert msr._final_score_board_doubt(None, MATCH, TEAM, None) == (
        " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en P1 0:20 (fin de P1 non lue)")
    assert seen == ["tableau"]
    _patch(monkeypatch, sheet_gap=False)
    assert msr._final_score_board_doubt(None, MATCH, TEAM, None) == ""
    _patch(monkeypatch, box=False)
    assert msr._final_score_board_doubt(None, MATCH, TEAM, None) == ""
