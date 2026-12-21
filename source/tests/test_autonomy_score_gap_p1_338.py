"""P1-338 : un saut de score > 2 (partie non filmée) ne bloque plus la détection des buts suivants."""
from services.autonomous_engine import infer_candidates


def obs(second, home, away, period, clock):
    return {"second": second, "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": 0.92, "raw_text": f"HOME {home} - {away} AWAY Q{period}"}


def test_goals_after_a_missing_period_are_still_detected():
    rows = [obs(0, 1, 0, 1, 479), obs(13, 1, 0, 1, 465), obs(26, 1, 0, 1, 452),
            obs(66, 5, 4, 3, 472), obs(79, 5, 4, 3, 459), obs(93, 5, 4, 3, 445),
            obs(106, 6, 4, 3, 432), obs(119, 6, 4, 3, 419)]
    cands = infer_candidates(rows, [])
    period = [c for c in cands if c.event_type == "period_change_candidate"]
    assert len(period) == 1 and "Q2 absente de la vidéo" in period[0].summary
    assert "1-0 → 5-4" in period[0].summary and period[0].evidence["skipped_periods"] == [2]
    goals = [c for c in cands if c.event_type.startswith("goal_candidate")]
    # seul le but VU (5-4 → 6-4) est un candidat ; les 8 buts de la Q2 non filmée ne le sont pas
    assert [(c.evidence["before"], c.evidence["after"]) for c in goals] == [([5, 4], [6, 4])]


def test_same_period_capture_gap_rebases_only_when_reread():
    gap = [obs(0, 1, 1, 2, 400), obs(12, 1, 1, 2, 388), obs(60, 4, 1, 2, 300), obs(72, 4, 1, 2, 288),
           obs(84, 4, 1, 2, 276), obs(96, 4, 2, 2, 264), obs(108, 4, 2, 2, 252)]
    goals = [c for c in infer_candidates(gap, []) if c.event_type.startswith("goal_candidate")]
    assert [(c.evidence["before"], c.evidence["after"]) for c in goals] == [([4, 1], [4, 2])]


def test_single_ocr_spike_is_not_a_new_baseline():
    spike = [obs(0, 1, 0, 1, 400), obs(12, 7, 0, 1, 388), obs(24, 1, 0, 1, 376), obs(36, 2, 0, 1, 364),
             obs(48, 2, 0, 1, 352)]
    goals = [c for c in infer_candidates(spike, []) if c.event_type.startswith("goal_candidate")]
    assert [(c.evidence["before"], c.evidence["after"]) for c in goals] == [([1, 0], [2, 0])]
