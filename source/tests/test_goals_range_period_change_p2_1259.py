"""P2-1259 : deux fichiers Q1 / Q2 (sonde du passage 493) — bandeau 3–2 jusqu'à la fin du fichier Q1, 5–4 dès le début
du fichier Q2 : « buts n° 4 à 5, entre 29,9 s et 32,0 s · revoir » envoyait chercher sur 2 s de vidéo des buts marqués
dans un passage non filmé. L'intervalle qui enjambe un changement de période le dit (rien n'est compté)."""
from services.analysis_diagnostics import goals_reconciliation


def _row(second, home, away, period):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": None, "raw_text": f"GRA {home}-{away} LIL Q{period}", "score_state_confirmed": True}


def test_range_across_a_period_change_is_flagged():
    rows = [_row(8.5, 3, 2, 1), _row(20.0, 3, 2, 1), _row(29.9, 3, 2, 1), _row(32.0, 5, 4, 2), _row(45.0, 5, 4, 2)]
    out = goals_reconciliation(rows, [], {"left": 5, "right": 4, "second": 45.0})
    later = [r for r in out["ranges"] if r["start_second"] is not None]
    assert {(r["side"], r["first_goal"], r["last_goal"]) for r in later} == {("left", 4, 5), ("right", 3, 4)}
    for r in later:
        assert r["periods"] == (1, 2)
        assert "entre 29,9 s et 32,0 s (lu en Q1 puis en Q2" in r["label"] and "fin de Q1 ou début de Q2" in r["label"]
    first = [r for r in out["ranges"] if r["start_second"] is None]
    assert first and all(r["periods"] is None and "(lu en" not in r["label"] for r in first)


def test_range_within_one_period_is_unchanged():
    rows = [_row(8.5, 0, 0, 1), _row(20.0, 0, 0, 1), _row(40.0, 2, 0, 1)]
    out = goals_reconciliation(rows, [], {"left": 2, "right": 0, "second": 40.0})
    assert out["ranges"][0]["periods"] is None
    assert out["ranges"][0]["label"] == "gauche du bandeau : buts n° 1 à 2, entre 20,0 s et 40,0 s"
