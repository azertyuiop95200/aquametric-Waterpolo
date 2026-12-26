"""P2-1458 : vidéo filmée dans une seule période autre que Q1 (« 2ND 8:00 » dès le début, aucun changement de période) :
Q1 absente de la vidéo jamais dite."""
from services.analysis_diagnostics import analysis_diagnostics, video_start_unfilmed


def _obs(second, home, away, period, clock, label=None):
    m, s = divmod(clock, 60)
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .86, "raw_text": f"GRA {home} - {away} LIL {label or f'Q{period}'} {m}:{s:02d}"}


def _q2_only():
    return [_obs(t, 0 if t < 30 else 1, 0, 2, 480 - int(t), "2ND") for t in (0, 3.2, 6.4, 12.8, 25.6, 32.0, 38.5, 51.3, 89.8)]


def test_single_period_video_says_earlier_periods_are_absent():
    rows = _q2_only()
    assert video_start_unfilmed(rows) == [1]
    diag = analysis_diagnostics({"observations": rows, "candidates": [], "summary": {}}, [])
    assert "Période Q1 absente de la vidéo" in diag["message"]
    assert 1 in diag["missing_periods"]
    q3 = [_obs(t, 4, 3, 3, 480 - int(t)) for t in (0, 5, 10)]
    assert video_start_unfilmed(q3) == [1, 2]
    assert "Périodes Q1, Q2 absentes de la vidéo" in analysis_diagnostics({"observations": q3, "candidates": []}, [])["message"]


def test_q1_video_or_unconfirmed_first_period_says_nothing():
    q1 = [_obs(t, 0, 0, 1, 480 - int(t)) for t in (0, 5, 10)]
    assert video_start_unfilmed(q1) == []
    assert "absente" not in analysis_diagnostics({"observations": q1, "candidates": []}, [])["message"]
    # Une seule lecture, ou les deux premières de périodes différentes : rien n'est affirmé.
    assert video_start_unfilmed([_obs(0, 0, 0, 2, 480)]) == []
    assert video_start_unfilmed([_obs(0, 0, 0, 2, 480), _obs(5, 0, 0, 1, 475), _obs(9, 0, 0, 1, 471)]) == []
    # Période non lue : rien.
    assert video_start_unfilmed([dict(_obs(t, 0, 0, 2, 480), period=None) for t in (0, 5)]) == []
    # Prolongation / tirs au but (période > 4) : rien.
    assert video_start_unfilmed([_obs(t, 9, 9, 5, 180) for t in (0, 5)]) == []
