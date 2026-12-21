"""P0-870 : ralenti sans mention « REPLAY » après un but : la fenêtre proposée contient le but, elle ne le suit pas."""
import random

import pytest

from services.autonomous_engine import infer_candidates
from services.scoreboard_refine import refine_observations


class _Match:
    """Tableau d'un match filmé en continu, ralenti de ``length`` s montrant l'ancien tableau ``delay`` s après chaque but."""

    def __init__(self, goals, *, delay=7, length=10, stops=()):
        self.goals, self.delay, self.length, self.stops = goals, delay, length, stops

    def clock(self, t):
        return int(480 - t + sum(max(0, min(t, b) - a) for a, b in self.stops))

    def read(self, t):
        shown = t
        for g, _side in self.goals:
            if g + self.delay <= t < g + self.delay + self.length:
                shown = g - 6 + (t - g - self.delay) * .5
        h, a = (sum(g <= shown and s == side for g, s in self.goals) for side in ("home", "away"))
        c = self.clock(shown)
        return {"second": round(float(t), 2), "home_score": h, "away_score": a, "period": 1, "clock_seconds": c,
                "ocr_confidence": .9, "raw_text": f"ROUEN {h} - {a} NICE Q1 {c // 60}:{c % 60:02d}"}

    def goals_found(self, rows):
        found = [c for c in infer_candidates(rows, []) if c.event_type.startswith(("goal_candidate_", "score_change_window_"))]
        assert len(found) == len(self.goals)
        for (g, side), c in zip(self.goals, found):
            assert c.event_type.endswith(side)
            assert c.evidence["bracket_start_second"] <= g <= c.evidence["bracket_end_second"], (g, c.evidence)
        return [c.evidence["bracket_end_second"] - c.evidence["bracket_start_second"] for c in found]


GOALS = [(72, "home"), (150, "away"), (233, "home"), (330, "home"), (401, "away")]


@pytest.mark.parametrize("step", [13, 19, 24, 31])
@pytest.mark.parametrize("delay,length", [(4, 8), (7, 10), (10, 16)])
def test_every_window_contains_its_goal_after_the_reread(step, delay, length):
    match = _Match(GOALS, delay=delay, length=length)
    rows = refine_observations([match.read(t) for t in range(1, 470, step)], match.read, budget=60)
    assert max(match.goals_found(rows)) <= 20
    assert len(rows) <= 470 // step + 1 + 60


def test_clock_stopped_after_the_goal_is_not_a_replay():
    match = _Match(GOALS, length=0, stops=((g, g + 40) for g, _ in GOALS))
    match.stops = tuple(match.stops)
    rows = [match.read(t) for t in range(1, 470, 6)]
    assert max(match.goals_found(rows)) <= 6


def test_missing_piece_of_video_is_still_reported_as_missing():
    """Morceau absent (P1-568) : aucune lecture d'avant ne s'accorde avec la suite, rien n'est pris pour un ralenti."""
    def row(second, clock, home):
        return {"second": second, "home_score": home, "away_score": 0, "period": 2, "clock_seconds": clock, "ocr_confidence": .9, "raw_text": "x"}
    rows = [row(100, 320, 1), row(110, 310, 1), row(120, 300, 1), row(130, 180, 2), row(140, 170, 2), row(150, 160, 2)]
    goal = next(c for c in infer_candidates(rows, []) if "home" in c.event_type)
    assert goal.evidence["unfilmed_gap"]["missing_play_s"] == 110 and goal.evidence["bracket_start_second"] == 120


def test_one_wrong_clock_reading_marks_nothing():
    match = _Match(GOALS, length=0)
    rng = random.Random(4)
    for _ in range(50):
        rows = [match.read(t) for t in range(1, 470, 6)]
        rows[rng.randrange(2, len(rows) - 2)]["clock_seconds"] -= rng.choice([20, 60, 120])
        assert max(match.goals_found(rows)) <= 50


def test_youtube_capture_rereads_the_frames_before_the_replay(monkeypatch):
    """Entrée 3 : images gardées toutes les 3 s, première passe toutes les 20 s environ, puis relecture autour des buts."""
    from types import SimpleNamespace

    import numpy as np

    from services import live_frame_match_analysis as live
    match = _Match(GOALS, delay=7, length=12)
    records = [{"index": k, "wall_second": 2.0 + 3 * k, "path": str(k)} for k in range(156)]
    monkeypatch.setattr(live, "ocr_available", lambda: True)
    monkeypatch.setattr(live.cv2, "imread", lambda path, *_a: np.full((72, 128, 3), int(path), np.uint8))
    monkeypatch.setattr(live, "ocr_image", lambda image: (match.read(2.0 + 3 * int(image[0, 0, 0]))["raw_text"], .95))
    for samples in (18, 24, 30):
        rows, _meta = live._focused_ocr_from_live_frames(
            records, [SimpleNamespace(name="r", x=0, y=0, w=1, h=.2)], source_duration=470, playback_rate=1, segments=1,
            moments=[], max_samples=samples)
        assert max(match.goals_found(rows)) <= 20
