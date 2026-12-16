"""P1-536 : but marqué à la sirène, affiché pour la première fois pendant la pause (« END OF Q1 4-2 ») ou au début de la
période suivante. Les lignes de pause / ralenti remplaçaient la référence de comparaison et le changement de score de part
et d'autre d'une fin de période n'était noté nulle part : le passage 3-2 → 4-2 disparaissait sans trace. Il n'est
toujours PAS compté comme but (truth gate v7 : jamais de but à travers une fin de période), mais proposé comme fenêtre
de score à vérifier, rattachée à la période qui se termine."""
from services.autonomous_engine import infer_candidates


def _row(second, period, clock, h, a, text="", **kw):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": h, "away_score": a,
            "ocr_confidence": 0.9, "normalized_text": text or f"Q{period} {h} {a}", **kw}


def _goals(rows):
    return [c for c in infer_candidates(rows, []) if c.event_type.startswith("goal_candidate")]


def _windows(rows):
    return [c for c in infer_candidates(rows, []) if c.event_type.startswith("score_change_window")]


def test_score_change_first_shown_during_break_is_kept_for_review():
    rows = [
        _row(10, 1, 20, 3, 2), _row(14, 1, 12, 3, 2), _row(18, 1, 5, 3, 2),
        _row(26, 1, 0, 4, 2, "END OF Q1 4 2", is_break=True), _row(40, 1, 0, 4, 2, "END OF Q1 4 2", is_break=True),
        _row(150, 2, 480, 4, 2), _row(154, 2, 476, 4, 2), _row(158, 2, 470, 4, 2),
    ]
    assert _goals(rows) == []
    windows = _windows(rows)
    assert len(windows) == 1
    w = windows[0]
    assert w.event_type == "score_change_window_home"
    assert w.evidence["before"] == [3, 2] and w.evidence["after"] == [4, 2]
    assert w.evidence["bracket_start_second"] == 18.0
    assert w.second == 18.0 and w.evidence["period"] == 1  # rattaché à la période qui se termine
    assert "sirène" in w.summary
    period_changes = [c for c in infer_candidates(rows, []) if c.event_type == "period_change_candidate"]
    assert len(period_changes) == 1


def test_score_change_shown_only_at_next_period_start_is_kept_for_review():
    rows = [_row(10, 1, 20, 3, 2), _row(18, 1, 5, 3, 2),
            _row(150, 2, 480, 3, 3), _row(154, 2, 476, 3, 3), _row(158, 2, 470, 3, 3)]
    assert _goals(rows) == []
    assert [w.event_type for w in _windows(rows)] == ["score_change_window_away"]


def test_replay_with_old_score_does_not_hide_or_create_goals():
    rows = [
        _row(10, 2, 300, 3, 2), _row(14, 2, 296, 3, 2),
        _row(20, 2, 290, 4, 2), _row(24, 2, 286, 4, 2),
        _row(30, 2, 286, 3, 2, "REPLAY Q2 3 2", is_replay=True),
        _row(36, 2, 280, 4, 2), _row(40, 2, 276, 4, 3), _row(44, 2, 272, 4, 3), _row(48, 2, 268, 4, 3),
    ]
    goals = _goals(rows)
    assert [(g.evidence["before"], g.evidence["after"]) for g in goals] == [([3, 2], [4, 2]), ([4, 2], [4, 3])]


def test_goal_inside_period_with_timeout_screen_between_is_seen():
    # Temps mort affiché (« BREAK ») entre la dernière lecture 3-2 et la reprise 4-2, même période : la comparaison se
    # fait entre lectures en jeu, la ligne de pause n'est jamais la référence.
    rows = [_row(10, 2, 300, 3, 2), _row(14, 2, 296, 3, 2),
            _row(20, 2, 296, 4, 2, "BREAK Q2 4 2", is_break=True),
            _row(30, 2, 290, 4, 2), _row(34, 2, 286, 4, 2), _row(38, 2, 282, 4, 2)]
    goals = _goals(rows)
    assert len(goals) == 1 and goals[0].evidence["before"] == [3, 2]


def test_skipped_period_score_change_still_not_counted():
    rows = [_row(10, 1, 20, 3, 2), _row(18, 1, 5, 3, 2),
            _row(150, 3, 480, 4, 2), _row(154, 3, 476, 4, 2), _row(158, 3, 470, 4, 2)]
    assert _goals(rows) == [] and _windows(rows) == []
