"""P1-538 : but à la sirène / pendant un temps mort — l'écran de pause affiche déjà le nouveau score bien avant la
reprise du jeu. La fenêtre « à vérifier » doit se terminer à cette lecture, pas à la reprise (sonde vidéo réelle :
« entre 26,6 s et 66,5 s » alors que « END OF Q1 4-2 » était lu dès 39,9 s)."""
from services.autonomous_engine import infer_candidates


def _row(sec, h, a, period, clock, text="", **kw):
    base = {"second": sec, "home_score": h, "away_score": a, "period": period, "clock_seconds": clock,
            "ocr_confidence": 0.9, "normalized_text": text or f"GRANVILLE {h} - {a} CNM P{period}"}
    base.update(kw)
    return base


def _windows(cands):
    return [c for c in cands if c.event_type.startswith(("score_change_window", "goal_candidate"))]


def test_buzzer_goal_window_ends_at_break_screen():
    obs = [
        _row(0.0, 3, 2, 1, 40), _row(13.3, 3, 2, 1, 26), _row(26.6, 3, 2, 1, 13),
        _row(39.9, 4, 2, 1, None, "GRANVILLE 4 - 2 CNM END OF Q1", is_break=True),
        _row(53.2, 4, 2, 1, None, "GRANVILLE 4 - 2 CNM END OF Q1", is_break=True),
        _row(66.5, 4, 2, 2, 469), _row(79.8, 4, 2, 2, 456),
    ]
    (win,) = _windows(infer_candidates(obs, []))
    assert win.event_type == "score_change_window_home"  # jamais un but compté
    assert win.evidence["bracket_start_second"] == 26.6
    assert win.evidence["bracket_end_second"] == 39.9
    assert win.evidence["bracket_end_source"] == "break"
    assert "39,9 s" in win.summary and "66,5 s" not in win.summary


def test_timeout_screen_with_new_score_narrows_in_period_goal():
    obs = [
        _row(0.0, 1, 1, 2, 300), _row(10.0, 1, 1, 2, 290),
        _row(20.0, 2, 1, 2, 280, "TIME OUT GRANVILLE 2 - 1 CNM", is_break=True),
        _row(40.0, 2, 1, 2, 275), _row(50.0, 2, 1, 2, 265),
    ]
    (goal,) = _windows(infer_candidates(obs, []))
    assert goal.event_type == "goal_candidate_home"
    assert (goal.evidence["bracket_start_second"], goal.evidence["bracket_end_second"]) == (10.0, 20.0)


def test_status_screen_with_old_score_does_not_narrow():
    obs = [
        _row(0.0, 1, 1, 2, 300), _row(10.0, 1, 1, 2, 290),
        _row(20.0, 1, 1, None, None, "REPLAY GRANVILLE 1 - 1 CNM", is_replay=True),
        _row(40.0, 2, 1, 2, 275), _row(50.0, 2, 1, 2, 265),
    ]
    (goal,) = _windows(infer_candidates(obs, []))
    assert goal.evidence["bracket_end_second"] == 40.0
    assert goal.evidence["bracket_end_source"] == "live_scoreboard"


# P1-539 : but à la sirène finale, nouveau score lu seulement sur l'écran de fin qui termine la vidéo.
def test_final_buzzer_goal_kept_as_window_never_goal():
    obs = [
        _row(0.0, 9, 9, 4, 20), _row(10.0, 9, 9, 4, 10), _row(19.0, 9, 9, 4, 1),
        _row(30.0, 10, 9, 4, None, "FINAL GRANVILLE 10 - 9 CNM", is_final=True),
        _row(40.0, 10, 9, 4, None, "FINAL GRANVILLE 10 - 9 CNM", is_final=True),
    ]
    (win,) = _windows(infer_candidates(obs, []))
    assert win.event_type == "score_change_window_home"
    assert (win.evidence["bracket_start_second"], win.evidence["bracket_end_second"]) == (19.0, 30.0)
    assert win.evidence["bracket_end_source"] == "final"
    assert "sirène" in win.summary


def test_single_end_screen_reading_or_big_jump_is_not_a_window():
    one = [_row(0.0, 9, 9, 4, 20), _row(19.0, 9, 9, 4, 1),
           _row(30.0, 10, 9, 4, None, "FINAL 10 - 9", is_final=True)]
    assert _windows(infer_candidates(one, [])) == []
    jump = [_row(0.0, 9, 9, 4, 20), _row(19.0, 9, 9, 4, 1),
            _row(30.0, 13, 9, None, None, "FINAL 13 - 9", is_final=True),
            _row(40.0, 13, 9, None, None, "FINAL 13 - 9", is_final=True)]
    assert _windows(infer_candidates(jump, [])) == []
    same = [_row(0.0, 9, 9, 4, 20), _row(19.0, 9, 9, 4, 1),
            _row(30.0, 9, 9, 4, None, "FINAL 9 - 9", is_final=True),
            _row(40.0, 9, 9, 4, None, "FINAL 9 - 9", is_final=True)]
    assert _windows(infer_candidates(same, [])) == []


def test_end_screen_without_period_reads_dashed_score_only():
    from services.scoreboard_ocr import parse_scoreboard_text as parse
    row = parse("GRANVILLE 10 — 9 CNM FINAL")
    assert (row["home_score"], row["away_score"], row["is_final"]) == (10, 9, True)
    assert (parse("FINAL 10-9")["home_score"], parse("FINAL 10-9")["away_score"]) == (10, 9)
    for text in ("FULL TIME 2026 3", "HALF TIME 4 3", "REPLAY 3-2", "GRANVILLE 10 - 9 CNM"):
        assert parse(text)["home_score"] is None, text
