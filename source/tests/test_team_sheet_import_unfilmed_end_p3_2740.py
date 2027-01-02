"""P3-2740 (lacune 713) : avis d'import « … ; par période — MT1 (P1–P2) : feuille A 3 – 1 B, codé A 2 – 0 B — à vérifier »
sans rappeler que la fin de MT1 n'est pas filmée (vidéo arrêtée en P2 6:30), alors que les sections du rapport le disent.
Maintenant la même clause suit le détail de la période. Rien n'est corrigé."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
HEAD = ("equipes.xlsx : feuille de totaux par équipe (pas ajoutée aux actions : les totaux du rapport sont recalculés à partir "
        "des actions) — buts de la feuille A 3 – 1 B, buts codés A 2 – 0 B : écart pour l'équipe A (but manquant, en trop ou "
        "mal attribué ?)")
CLAUSE = " ; fin de MT1 non filmée (vidéo arrêtée en P2 6:30) : des buts marqués ensuite peuvent manquer au codage"


def _patch(monkeypatch, end):
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: end if key == "video_end_unfilmed" else None)
    monkeypatch.setattr(msr, "_video_end_pending", lambda db, match: None)


def test_half_end_unfilmed_cited(monkeypatch):
    _patch(monkeypatch, {"period": 2, "clock": 390, "later_periods": [3, 4]})
    c = HEAD + " ; par période — MT1 (P1–P2) : feuille A 3 – 1 B, codé A 2 – 0 B — à vérifier"
    assert msr._team_sheet_conflicts_unfilmed_end(None, MATCH, [c, "autre"]) == [
        HEAD + " ; par période — MT1 (P1–P2) : feuille A 3 – 1 B, codé A 2 – 0 B" + CLAUSE + " — à vérifier", "autre"]


def test_quarter_and_other_period_untouched(monkeypatch):
    _patch(monkeypatch, {"period": 2, "clock": 390})
    c = (HEAD + " ; par période — P1 : feuille A 2 – 0 B, codé A 1 – 0 B ; P2 : feuille A 1 – 1 B, codé A 1 – 0 B — à vérifier")
    out = msr._team_sheet_conflicts_unfilmed_end(None, MATCH, [c])[0]
    assert "codé A 1 – 0 B ; P2" in out  # P1 : vidéo arrêtée en P2, rien à ajouter
    assert out.endswith("P2 : feuille A 1 – 1 B, codé A 1 – 0 B ; fin de P2 non filmée (vidéo arrêtée en P2 6:30) : des buts "
                        "marqués ensuite peuvent manquer au codage — à vérifier")


def test_nothing_when_not_a_possible_cause(monkeypatch):
    c = HEAD + " ; par période — MT1 (P1–P2) : feuille A 3 – 1 B, codé A 2 – 0 B — à vérifier"
    _patch(monkeypatch, None)  # vidéo filmée jusqu'au bout / pas d'analyse
    assert msr._team_sheet_conflicts_unfilmed_end(None, MATCH, [c]) == [c]
    _patch(monkeypatch, {"period": 2, "clock": 0})  # arrêt à la fin de P2 : MT1 filmée en entier
    assert msr._team_sheet_conflicts_unfilmed_end(None, MATCH, [c]) == [c]
    _patch(monkeypatch, {"period": 2, "clock": 390, "score": [3, 1]})  # dernier score lu 3–1 : déjà atteint avant l'arrêt
    assert msr._team_sheet_conflicts_unfilmed_end(None, MATCH, [c]) == [c]
    _patch(monkeypatch, {"period": 2, "clock": 390})  # codage au-dessus du tableau : la fin non filmée n'explique rien
    low = HEAD + " ; par période — MT1 (P1–P2) : feuille A 1 – 0 B, codé A 2 – 0 B — à vérifier"
    assert msr._team_sheet_conflicts_unfilmed_end(None, MATCH, [low]) == [low]
