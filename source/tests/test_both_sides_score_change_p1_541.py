"""P1-541 : les deux équipes marquent entre deux lectures du bandeau (bandeau masqué pendant un temps mort plein écran,
lectures espacées d'un long match) ou le score change alors que le chrono remonte sans période lue. Avant : aucune
trace, le score final lu différait des buts listés sans explication. Jamais compté comme but (ordre inconnu)."""
from services.autonomous_engine import infer_candidates


def _row(sec, h, a, period, clock):
    return {"second": sec, "home_score": h, "away_score": a, "period": period, "clock_seconds": clock,
            "ocr_confidence": 0.9, "normalized_text": f"GRANVILLE {h} - {a} CNM"}


def _windows(cands):
    return [c for c in cands if c.event_type.startswith(("score_change_window", "goal_candidate"))]


def test_both_teams_score_while_scoreboard_hidden_keeps_two_windows_never_counted():
    obs = [_row(0, 3, 2, 2, 300), _row(10, 3, 2, 2, 290),
           _row(200, 4, 3, 2, 120), _row(210, 4, 3, 2, 110), _row(220, 4, 3, 2, 100)]
    wins = _windows(infer_candidates(obs, []))
    assert sorted(c.event_type for c in wins) == ["score_change_window_away", "score_change_window_home"]
    for c in wins:
        assert (c.evidence["bracket_start_second"], c.evidence["bracket_end_second"]) == (10.0, 200.0)
        assert c.evidence["before"] == [3, 2] and c.evidence["after"] == [4, 3] and c.evidence["delta"] == 1
        assert c.evidence["both_sides_changed"] is True
        assert "ordre des buts" in c.summary


def test_both_teams_score_across_period_end_attached_to_ending_period():
    obs = [_row(0, 3, 2, 2, 30), _row(10, 3, 2, 2, 20),
           _row(400, 4, 3, 3, 480), _row(410, 4, 3, 3, 470), _row(420, 4, 3, 3, 460)]
    cands = infer_candidates(obs, [])
    wins = _windows(cands)
    assert sorted(c.event_type for c in wins) == ["score_change_window_away", "score_change_window_home"]
    assert all(c.evidence["period"] == 2 and c.second == 10.0 for c in wins)
    assert any(c.event_type == "period_change_candidate" for c in cands)


def test_clock_jump_up_with_unread_period_keeps_score_change_window():
    obs = [_row(0, 3, 2, None, 30), _row(10, 3, 2, None, 20),
           _row(400, 4, 2, None, 470), _row(410, 4, 2, None, 460), _row(420, 4, 2, None, 450)]
    (win,) = _windows(infer_candidates(obs, []))
    assert win.event_type == "score_change_window_home"
    assert "chrono a remonté" in win.summary


def test_too_large_or_unchanged_scores_create_nothing_new():
    # +2 / +2 entre deux lectures : saut trop grand pour être expliqué, rien n'est inventé
    obs = [_row(0, 3, 2, 2, 300), _row(10, 3, 2, 2, 290), _row(200, 5, 4, 2, 120), _row(210, 5, 4, 2, 110),
           _row(220, 5, 4, 2, 100)]
    assert _windows(infer_candidates(obs, [])) == []
    obs = [_row(0, 3, 2, 2, 300), _row(10, 3, 2, 2, 290), _row(200, 3, 2, 2, 280), _row(210, 3, 2, 2, 270)]
    assert _windows(infer_candidates(obs, [])) == []
