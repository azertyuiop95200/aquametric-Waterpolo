"""P1-2360 (sonde 676 `sonde_un_fichier_pause.py --xlsx fichiers --feuilles q3 --tableaux mt-ecart`) : score final pris dans les
deux fichiers (tableau d'équipes de mi-temps 3 – 1, feuilles par joueuse de quart 2 – 2 → 3 – 2, P3-1822), codage 2 – 1 de P1 / P2.
L'en-tête disait « écart avec le score codé (2 – 1) non expliqué par les périodes non codées (tableau d'équipes de MT2 : 0 – 0) »
alors que la feuille par joueuse, source du score de Lille, lui donne 1 but en P3 non codée : l'écart de Lille est expliqué.
Maintenant chaque équipe est lue dans le fichier d'où vient son score ; seule Granville est nommée. Rien n'est corrigé."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import analytics.events as ev
import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
CODED = [{"type": "tir", "issue": "but", "equipe": T, "periode": p} for T, p in (("A", 1), ("B", 2), ("A", 2))]
TEAM_SHEET = {"mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}, "A": {"buts": 3}, "B": {"buts": 1}}
BOX = ({1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}, 4: {"A": 0, "B": 0}}, False)


def _patch(monkeypatch, box=BOX):
    monkeypatch.setattr(msr, "_coding", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (480, None))
    monkeypatch.setattr(ev, "load_events", lambda text, period_s=None, overtime_s=None: (list(CODED), []))
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="y"))
    monkeypatch.setattr(msr, "_box_period_goals", lambda db, match, text: box)
    monkeypatch.setattr(msr, "_names", lambda match, coding: ("Granville", "Lille"))
    monkeypatch.setattr(msr, "_uncoded_gap_unfilmed_end", lambda *a, **k: "")
    monkeypatch.setattr(msr, "_rejected_goals_cause", lambda *a, **k: "")


def test_each_team_read_in_its_own_file(monkeypatch):
    _patch(monkeypatch)
    out = msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 2}, TEAM_SHEET,
                                             team_src={"A": "tableau", "B": "feuille"})
    assert out == (" ; à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées pour Granville "
                   "(tableau d'équipes de MT2 : 0 but)"), out
    assert "Lille" not in out and "0 – 0" not in out


def test_both_explained_nothing(monkeypatch):
    _patch(monkeypatch)
    sheet = {"mi_temps": {1: {"A": 2, "B": 1}, 2: {"A": 1, "B": 0}}}
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 2}, sheet,
                                              team_src={"A": "tableau", "B": "feuille"}) == ""


def test_player_sheet_team_unexplained_named_with_its_sheets(monkeypatch):
    _patch(monkeypatch, box=({1: {"A": 1, "B": 1}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}, False))
    sheet = {"mi_temps": {1: {"A": 2, "B": 1}, 2: {"A": 1, "B": 0}}}
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 2}, sheet,
                                              team_src={"A": "tableau", "B": "feuille"}) == (
        " ; à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées pour Lille "
        "(feuilles de P3, P4 : 0 but)")


def test_without_team_src_unchanged(monkeypatch):
    _patch(monkeypatch)
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, TEAM_SHEET) == (
        " ; à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées "
        "(tableau d'équipes de MT2 : 0 – 0)")
