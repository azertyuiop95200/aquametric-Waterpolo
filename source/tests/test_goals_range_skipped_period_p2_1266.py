"""P2-1266 : sonde Q1.mp4 + Q3.mp4 (Q2 oubliée) : « buts n° 4 à 5, entre 24,9 s et 28,4 s (lu en Q1 puis en Q3 : …
fin de Q1 ou début de Q3) » oubliait que TOUTE la Q2 manque : c'est là que ces buts ont le plus probablement été marqués."""
from services.analysis_diagnostics import goals_reconciliation


def _row(second, home, away, period):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": None, "raw_text": f"GRA {home}-{away} LIL Q{period}", "score_state_confirmed": True}


def _labels(p_after):
    rows = [_row(8.5, 3, 2, 1), _row(20.0, 3, 2, 1), _row(24.9, 3, 2, 1), _row(28.4, 5, 4, p_after), _row(45.0, 5, 4, p_after)]
    out = goals_reconciliation(rows, [], {"left": 5, "right": 4, "second": 45.0})
    return [r["label"] for r in out["ranges"] if r["start_second"] is not None]


def test_skipped_period_is_named():
    for label in _labels(3):
        assert "fin de Q1, Q2 (absente de la vidéo) ou début de Q3)" in label
    for label in _labels(4):
        assert "fin de Q1, Q2 et Q3 (absentes de la vidéo) ou début de Q4)" in label


def test_consecutive_periods_unchanged():
    for label in _labels(2):
        assert label.endswith("fin de Q1 ou début de Q2)")
