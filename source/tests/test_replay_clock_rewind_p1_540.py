"""P1-540 : ralenti SANS mention « REPLAY » qui rediffuse l'action avec le bandeau d'origine (chrono plus haut, ancien
score). Avant : le vrai but devenait une simple fenêtre « non confirmée » et un second but était compté pendant le
ralenti, avec une fenêtre fausse."""
from services.autonomous_engine import infer_candidates


def _row(sec, h, a, period, clock):
    return {"second": sec, "home_score": h, "away_score": a, "period": period, "clock_seconds": clock,
            "ocr_confidence": 0.9, "normalized_text": f"GRANVILLE {h} - {a} CNM Q{period}"}


def _windows(cands):
    return [c for c in cands if c.event_type.startswith(("score_change_window", "goal_candidate"))]


def test_unlabelled_replay_with_old_overlay_does_not_duplicate_goal():
    obs = [_row(0, 3, 2, 2, 300), _row(10, 3, 2, 2, 290), _row(20, 3, 2, 2, 280), _row(30, 4, 2, 2, 275),
           # ralenti : action d'avant le but, chrono plus haut, ancien score
           _row(35, 3, 2, 2, 285), _row(40, 3, 2, 2, 282), _row(45, 3, 2, 2, 279),
           _row(60, 4, 2, 2, 270), _row(70, 4, 2, 2, 260), _row(80, 4, 2, 2, 250)]
    (goal,) = _windows(infer_candidates(obs, []))
    assert goal.event_type == "goal_candidate_home"
    assert (goal.evidence["bracket_start_second"], goal.evidence["bracket_end_second"]) == (20.0, 30.0)


def test_ocr_spike_with_running_or_stopped_clock_still_disproved():
    for later_clock in (270, 280):  # chrono qui décompte / chrono arrêté : pas un ralenti
        obs = [_row(0, 3, 2, 2, 300), _row(10, 3, 2, 2, 290), _row(20, 4, 2, 2, 280),
               _row(30, 3, 2, 2, later_clock), _row(40, 3, 2, 2, 260), _row(50, 3, 2, 2, 250)]
        cands = _windows(infer_candidates(obs, []))
        assert [c.event_type for c in cands] == ["score_change_window_home"]  # pic gardé à vérifier, jamais compté


def test_unknown_period_or_late_reading_is_not_marked_replay():
    # période illisible : la remontée du chrono peut être une nouvelle période, rien n'est supposé
    obs = [_row(0, 3, 2, None, 30), _row(10, 4, 2, None, 20), _row(20, 3, 2, None, 480), _row(30, 3, 2, None, 470),
           _row(40, 3, 2, None, 460)]
    assert [c.event_type for c in _windows(infer_candidates(obs, []))] == ["score_change_window_home"]
    # plus de 45 s après la dernière lecture en jeu : pas traité comme ralenti
    obs = [_row(0, 3, 2, 2, 300), _row(10, 4, 2, 2, 290), _row(70, 3, 2, 2, 295), _row(80, 3, 2, 2, 285),
           _row(90, 3, 2, 2, 275)]
    assert [c.event_type for c in _windows(infer_candidates(obs, []))] == ["score_change_window_home"]


def test_replay_before_first_new_score_reading_does_not_open_goal_window():
    obs = [_row(0, 3, 2, 2, 300), _row(10, 3, 2, 2, 290),
           # but vers 288, célébration, ralenti avec l'ancien bandeau (chrono 296 → 291)
           _row(25, 3, 2, 2, 296), _row(30, 3, 2, 2, 293), _row(35, 3, 2, 2, 291),
           _row(45, 4, 2, 2, 288), _row(55, 4, 2, 2, 278), _row(65, 4, 2, 2, 268)]
    (goal,) = _windows(infer_candidates(obs, []))
    assert goal.event_type == "goal_candidate_home"
    assert goal.evidence["bracket_start_second"] == 10.0  # avant : 35,0 s (pendant le ralenti)
