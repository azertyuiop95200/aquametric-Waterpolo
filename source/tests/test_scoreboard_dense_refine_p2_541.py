"""P2-541 : relecture dense du bandeau (dichotomie) dans les écarts où le score change. Avant : une lecture toutes les
~25–50 s, fenêtres de but aussi larges, deux buts (un de chaque côté) entre deux lectures jamais séparés."""
from services.autonomous_engine import infer_candidates
from services.scoreboard_refine import refine_observations, score_gaps


def _row(sec, h, a, period=2, clock=None, text=None):
    return {"second": float(sec), "home_score": h, "away_score": a, "period": period,
            "clock_seconds": clock if clock is not None else max(0, 480 - int(sec)),
            "ocr_confidence": 0.9, "normalized_text": text or f"GRANVILLE {h} - {a} CNM Q{period}"}


def _truth(goals):
    """Lecteur simulé d'une vidéo : score réel à chaque instant (liste de (seconde, côté))."""
    def read_at(second):
        h, a = 3, 2
        for t, side in goals:
            if second >= t:
                h, a = (h + 1, a) if side == "home" else (h, a + 1)
        return _row(second, h, a)
    return read_at


def _goals(cands):
    return [c for c in cands if c.event_type.startswith(("score_change_window", "goal_candidate"))]


def test_both_sides_goals_between_two_sparse_readings_are_separated_and_narrowed():
    read = _truth([(110.0, "home"), (170.0, "away")])
    sparse = [read(s) for s in (0, 50, 100, 200, 250, 300)]
    assert [len(_goals(infer_candidates(sparse, [])))] == [2]  # deux fenêtres 100–200 s, ordre inconnu
    refined = refine_observations(sparse, read, budget=24)
    goals = _goals(infer_candidates(refined, []))
    assert [g.evidence["side"] for g in goals] == ["home", "away"]
    assert not any(g.evidence.get("both_sides_changed") for g in goals)
    for g, truth in zip(goals, (110.0, 170.0)):
        start, end = g.evidence["bracket_start_second"], g.evidence["bracket_end_second"]
        assert start < truth <= end and end - start <= 4.0
    assert len(refined) - len(sparse) <= 24


def test_budget_is_respected_and_no_reading_is_invented():
    calls = []

    def read(second):
        calls.append(second)
        return _truth([(110.0, "home")])(second)

    sparse = [_truth([(110.0, "home")])(s) for s in (0, 100, 200, 300)]
    refined = refine_observations(sparse, read, budget=3)
    assert len(calls) == 3
    added = [r for r in refined if r.get("refined")]
    assert sorted(r["second"] for r in added) == sorted(calls)


def test_hidden_scoreboard_gap_is_abandoned_without_inventing():
    sparse = [_row(0, 3, 2), _row(10, 3, 2), _row(200, 4, 2), _row(210, 4, 2)]
    calls = []

    def read(second):  # temps mort plein écran : aucune lecture
        calls.append(second)
        return None

    refined = refine_observations(sparse, read, budget=10)
    assert len(calls) == 3 and refined == sorted(sparse, key=lambda r: r["second"])


def test_status_screens_and_unchanged_scores_are_not_gaps():
    rows = [_row(0, 3, 2), _row(50, 3, 2), _row(60, 4, 2, text="REPLAY 4-2"), _row(100, 3, 2)]
    assert score_gaps(rows) == []
    assert score_gaps([_row(0, 3, 2), _row(3, 4, 2)]) == []  # écart déjà plus étroit que 4 s


def _write_video(path, goals, duration=120, fps=2):
    import cv2
    import numpy as np
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 360))
    for i in range(duration * fps):
        sec = i / fps
        h, a = 3, 2
        for t, side in goals:
            if sec >= t:
                h, a = (h + 1, a) if side == "home" else (h, a + 1)
        img = np.full((360, 640, 3), (178, 111, 31), dtype=np.uint8)
        cv2.rectangle(img, (20, 300), (620, 350), (0, 0, 0), -1)
        clock = max(0, 480 - int(sec))
        cv2.putText(img, f"Q2 {clock // 60}:{clock % 60:02d} GRANVILLE {h} - {a} CNM", (30, 336),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2)
        writer.write(img)
    writer.release()


def test_real_video_dense_rereading_separates_two_goals(tmp_path):
    import pytest
    import services.scoreboard_ocr as ocr
    from services.scoreboard_refine import refine_video_observations
    if not ocr.tesseract_available():
        pytest.skip("Tesseract absent")
    video = tmp_path / "match.mp4"
    _write_video(video, [(47.0, "home"), (63.0, "away")])
    rois = [{"name": "bas", "x": 0.0, "y": 0.80, "w": 1.0, "h": 0.2}]
    sparse = [o.to_dict() for o in ocr.sample_scoreboard_observations(video, rois, 120.0, max_samples=8)]
    assert len(sparse) >= 6, sparse
    refined = refine_video_observations(video, rois, sparse, budget=24)
    goals = _goals(infer_candidates(refined, []))
    assert [g.evidence["side"] for g in goals] == ["home", "away"], [g.summary for g in goals]
    for g, truth in zip(goals, (47.0, 63.0)):
        start, end = g.evidence["bracket_start_second"], g.evidence["bracket_end_second"]
        assert start < truth <= end + 0.5 and end - start <= 5.0, g.summary
