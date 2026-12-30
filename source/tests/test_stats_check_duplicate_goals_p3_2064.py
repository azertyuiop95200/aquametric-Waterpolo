"""P3-2064 : deux fichiers vidéo qui se recouvrent, le même but codé dans les deux avec une joueuse différente (sonde 646
`sonde_deux_fichiers.py --chevauchement --chevauchement-variante joueur --feuilles juste`) : la page Statistiques disait en
haut « le codage donnait déjà 2–1 … but en trop … à vérifier », mais « Granville : 2 buts codés au même instant (P1 01:45) —
doublon probable » seulement en bas (« Qualité des données ») ; la page résultat les dit l'un après l'autre."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille", match_date=None)
DUP = "Granville : 2 buts codés au même instant (P1 01:45) — doublon probable."


def _run(monkeypatch, status, coherence):
    import analytics.app_bridge as bridge
    from services import analysis_product
    monkeypatch.setattr(analysis_product, "cached_snapshot",
                        lambda db, match: {"diagnostics": {"latest_repeated_score": {"left": 1, "right": 1}}})
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (480, None))
    monkeypatch.setattr(msr, "match_pool", lambda db, match: None)
    monkeypatch.setattr(bridge, "coding_summary", lambda *a, **kw: {"score": {"A": 2, "B": 1}, "coherence": coherence})
    monkeypatch.setattr(bridge, "score_check", lambda *a, **kw: {"status": status, "message": "Écart à vérifier : but en trop."})
    coding = SimpleNamespace(event_count=3, csv_text="")
    return msr._scoreboard_check_html(None, MATCH, coding, ("Granville", "Lille"))


def test_duplicate_goals_said_with_the_gap(monkeypatch):
    html = _run(monkeypatch, "ecart", [DUP, "Autre contrôle."])
    assert 'id="scoreBoardCheckDuplicates"' in html
    assert "Contrôle de cohérence : Granville : 2 buts codés au même instant (P1 01:45) — doublon probable." in html
    assert "Autre contrôle" not in html


def test_not_said_without_gap_or_duplicate(monkeypatch):
    assert "scoreBoardCheckDuplicates" not in _run(monkeypatch, "concordant", [DUP])
    assert "scoreBoardCheckDuplicates" not in _run(monkeypatch, "ecart", ["Autre contrôle."])
    assert "scoreBoardCheckDuplicates" not in _run(monkeypatch, "ecart", [])
