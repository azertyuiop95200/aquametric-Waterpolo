"""P2-1264 : le message du rapport disait « morceau de jeu absent de la vidéo à l'intérieur des périodes filmées » même
pour une fin ou un début de période absents (P2-1260 / P2-1261), situés AUX changements de période."""
from services.analysis_diagnostics import analysis_diagnostics


def _row(second, period, clock):
    return {"second": float(second), "home_score": 3, "away_score": 2, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [3, 2], "raw_text": f"GRA 3-2 LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False}


def test_period_change_gap_is_not_said_inside_periods():
    rows = [_row(0, 1, 420), _row(10, 1, 410), _row(20, 1, 400), _row(22, 2, 300), _row(32, 2, 290)]
    msg = analysis_diagnostics({"observations": rows}, [])["message"]
    assert "1 morceau de jeu absent de la vidéo aux changements de période (au moins" in msg
    assert "à l’intérieur des périodes filmées" not in msg


def test_inside_and_change_gaps_together():
    # Q1 : chrono 7:00 → 5:00 en 10 s de vidéo (trou interne), puis Q2 dès 4:00 alors que Q1 restait à 4:40.
    rows = [_row(0, 1, 420), _row(10, 1, 410), _row(20, 1, 290), _row(30, 1, 280),
            _row(32, 2, 240), _row(42, 2, 230)]
    msg = analysis_diagnostics({"observations": rows}, [])["message"]
    assert "2 morceaux de jeu absents de la vidéo à l’intérieur des périodes filmées ou à leurs changements" in msg


def test_inside_gap_wording_unchanged():
    rows = [_row(0, 1, 420), _row(10, 1, 410), _row(20, 1, 290), _row(30, 1, 280)]
    msg = analysis_diagnostics({"observations": rows}, [])["message"]
    assert "1 morceau de jeu absent de la vidéo à l’intérieur des périodes filmées (environ" in msg
