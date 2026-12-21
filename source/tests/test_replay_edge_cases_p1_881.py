"""P1-881 / P1-882 / P1-883 : cas laissés par P0-871 (chrono arrêté après le but, puis ralenti). But à la sirène dont le
ralenti déborde sur la pause, tableau sans chrono, ralenti plein écran sans tableau, capture lue en ×2, repli vidéo d'une
capture en 4 vues. Lectures simulées d'un match entier, buts à instants connus."""
import random
from types import SimpleNamespace

import pytest

from services.autonomous_engine import infer_candidates
from services.scoreboard_refine import refine_observations

PERIOD = 480


class _Match:
    """4 périodes ; après chaque but, chrono arrêté 25 s et ralenti de ``length`` s montrant l'ancien tableau."""

    def __init__(self, seed, mode="none", clock=True, delay=7, length=12):
        rng = random.Random(seed)
        self.mode, self.has_clock, self.delay, self.length = mode, clock, delay, length
        self.goals, self.parts, t = [], [], 0.0
        for period in range(1, 5):
            c = PERIOD
            marks = sorted((g + rng.randrange(9) for g in rng.sample(range(60, PERIOD - 25, 35), 4)), reverse=True)
            for g in marks + [rng.randrange(1, 7)]:  # le dernier : juste avant la sirène
                self.parts.append((t, t + c - g, period, c, "play"))
                t, c = t + c - g, g
                self.goals.append((t, rng.choice(["home", "away"])))
                if g >= 8:
                    self.parts.append((t, t + 25, period, c, "stopped"))
                    t += 25
            self.parts.append((t, t + c, period, c, "play"))
            self.parts.append((t + c, t + c + 120, period, 0, "break"))
            t += c + 120
        self.end = t

    def read(self, t):
        if not 0 <= t < self.end:
            return None
        shown, replay = t, False
        for g, _side in self.goals:
            if g + self.delay <= t < g + self.delay + self.length:
                shown, replay = g - 6 + (t - g - self.delay) * .5, True
        if replay and self.mode == "hidden":
            return None
        start, _end, period, c, state = next(p for p in self.parts if p[0] <= shown < p[1])
        c = int(c - (shown - start)) if state == "play" else int(c)
        h, a = (sum(g <= shown and s == side for g, s in self.goals) for side in ("home", "away"))
        board = f"ROUEN {h} - {a} NICE Q{period}" + (f" {c // 60}:{c % 60:02d}" if self.has_clock else "")
        row = {"second": round(float(t), 2), "home_score": h, "away_score": a, "period": period,
               "clock_seconds": c if self.has_clock else None, "ocr_confidence": .9, "raw_text": board}
        if state == "break" and not replay and t - start > 12:
            row.update(is_break=True, clock_seconds=None, raw_text=f"END OF Q{period} {h}-{a}")
        if replay and self.mode == "label":
            row.update(is_replay=True, raw_text="REPLAY " + board)
        return row

    def check(self, rows):
        found = [c for c in infer_candidates(rows, []) if c.event_type.startswith(("goal_candidate_", "score_change_window_"))]
        assert len(found) == len(self.goals)
        spans = sorted((c.evidence["bracket_start_second"], c.evidence["bracket_end_second"], c.event_type) for c in found)
        for (g, side), (start, end, kind) in zip(self.goals, spans):
            assert kind.endswith(side) and start - 1 <= g <= end + 1, (g, start, end)
        return max(end - start for start, end, _kind in spans)


@pytest.mark.parametrize("mode", ["none", "label", "hidden"])
@pytest.mark.parametrize("clock", [True, False])
@pytest.mark.parametrize("delay,length,step", [(4, 12, 20), (7, 8, 25), (10, 16, 25)])
def test_every_window_of_the_match_contains_its_goal(mode, clock, delay, length, step):
    match = _Match(f"{mode}{delay}", mode, clock, delay, length)
    calls = []

    def read(t):
        calls.append(t)
        return match.read(t)

    first = [r for r in (match.read(3 + k * step) for k in range(int(match.end / step))) if r]
    assert match.check(refine_observations(first, read, budget=120, replay_budget=150)) <= 4
    assert len(calls) <= 270


def test_a_real_late_goal_is_not_moved():
    """Aucun ralenti, chrono arrêté longtemps (exclusion) AVANT le but : les contrôles ne changent pas la fenêtre."""
    def read(t):
        clock = 300 - t if t < 100 else (200 if t < 140 else 340 - t)
        home = int(t >= 150)
        return {"second": float(t), "home_score": home, "away_score": 0, "period": 1, "clock_seconds": int(clock),
                "ocr_confidence": .9, "raw_text": "x"}
    rows = refine_observations([read(t) for t in range(0, 220, 20)], read, budget=32, replay_budget=32)
    goal, = [c for c in infer_candidates(rows, []) if c.event_type == "goal_candidate_home"]
    assert goal.evidence["bracket_start_second"] <= 150 <= goal.evidence["bracket_end_second"] <= 155


@pytest.mark.parametrize("clock", [True, False])
@pytest.mark.parametrize("spacing,segments,rate", [(3.0, 1, 1), (1.5, 4, 2)])
def test_youtube_capture_finds_the_frame_before_the_replay(monkeypatch, clock, spacing, segments, rate):
    """Entrée 3 : images gardées pendant la lecture ; celle d'avant le ralenti montre déjà le nouveau score."""
    from services import live_frame_match_analysis as live
    match = _Match("live", clock=clock, delay=5, length=10)
    span = match.end / segments
    records = [{"index": k, "wall_second": 1 + spacing * k, "path": str(k)} for k in range(int(span / rate / spacing))]
    monkeypatch.setattr(live, "ocr_available", lambda: True)
    monkeypatch.setattr(live, "cv2", SimpleNamespace(imread=lambda path, *_a: int(path), IMREAD_COLOR=1))
    monkeypatch.setattr(live, "_pane", lambda image, seg, _n: SimpleNamespace(size=1, t=seg * span + (1 + spacing * image) * rate))
    monkeypatch.setattr(live, "_roi", lambda pane, _rect: pane.t)
    monkeypatch.setattr(live, "ocr_image", lambda t: ((match.read(t) or {}).get("raw_text", ""), .95))
    rows, meta = live._focused_ocr_from_live_frames(
        records, [SimpleNamespace(name="r", x=0, y=0, w=1, h=.2)], source_duration=match.end, playback_rate=rate,
        segments=segments, moments=[], max_samples=240, budget_seconds=180)
    assert match.check(rows) <= 25
    assert meta["refined_targets"] <= live.MAX_REFINED_TOTAL + live.MAX_REPLAY_CHECKS


ROI = SimpleNamespace(name="r", x=0, y=0, w=1, h=.2)


@pytest.mark.parametrize("clock", [True, False])
def test_video_fallback_of_a_four_view_capture_is_refined(monkeypatch, clock):
    """P1-883 : capture ×2 en 4 vues sans images gardées : fenêtres de ~55 s avant, 4 s maintenant."""
    from services import mosaic_match_analysis as mosaic
    match = _Match("mosaic", clock=clock)
    span = match.end / 4
    monkeypatch.setattr(mosaic, "ocr_available", lambda: True)
    monkeypatch.setattr(mosaic.cv2, "VideoCapture", lambda _p: SimpleNamespace(isOpened=lambda: True, release=lambda: None))
    monkeypatch.setattr(mosaic, "_read_at", lambda _cap, second: second)
    monkeypatch.setattr(mosaic, "_pane", lambda frame, seg, _n: seg * span + frame * 2)
    monkeypatch.setattr(mosaic, "_roi", lambda pane, _rect: pane)
    monkeypatch.setattr(mosaic, "ocr_image", lambda t: ((match.read(t) or {}).get("raw_text", ""), .95))

    def run(samples):
        return mosaic._ocr_observations("x", [ROI], capture_duration=span / 2, source_start=0, source_duration=match.end,
                                        playback_rate=2.0, segments=4, max_samples=samples)
    rows, meta = run(96)
    assert match.check(rows) <= 4 and meta["refined_readings"] > 0
    assert run(8)[1]["refined_readings"] == 0  # premier rapport volontairement minimal : inchangé


def test_double_speed_capture_is_refined_in_match_seconds(monkeypatch):
    """P1-882 : fichier lu en ×2 : le chrono n'avance pas deux fois trop vite, les fenêtres sont en secondes de match."""
    from services import scoreboard_ocr, scoreboard_refine
    match = _Match("x2")
    asked = []

    def read_frame(_cap, second, _rois):
        asked.append(second)
        row = match.read(second * 2)
        return SimpleNamespace(to_dict=lambda: {**row, "second": second}) if row else None
    monkeypatch.setattr(scoreboard_ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(scoreboard_ocr, "read_frame_observation", read_frame)
    import cv2
    monkeypatch.setattr(cv2, "VideoCapture", lambda _p: SimpleNamespace(isOpened=lambda: True, release=lambda: None))
    offset = 600.0
    first = [{**r, "second": r["second"] + offset} for r in (match.read(3 + k * 25) for k in range(int(match.end / 25))) if r]
    rows = scoreboard_refine.refine_video_observations(
        "x", [{"name": "r"}], first, budget=120, replay_budget=150, time_offset=offset, time_scale=2.0)
    assert max(asked) <= match.end / 2
    assert match.check([{**r, "second": r["second"] - offset} for r in rows]) <= 4


def _rows(times, clock_at, goal):
    return [{"second": float(t), "home_score": int(t >= goal), "away_score": 0, "period": 1, "clock_seconds": clock_at(t),
             "ocr_confidence": .9, "raw_text": "x"} for t in times]


def _goal(rows):
    goal, = [c for c in infer_candidates(rows, []) if c.event_type.endswith("_home")]
    return goal


def test_doubt_is_written_only_when_nothing_rules_out_a_replay():
    """P1-884 : images espacées de 6 s, chrono qui s'est arrêté avant la dernière lecture : doute dit, fenêtre inchangée."""
    times = range(0, 160, 6)
    stopped = _goal(_rows(times, lambda t: int(400 - t + max(0, min(t, 90) - 75)), 100))
    assert stopped.evidence["replay_possible_before"] and "25 secondes qui la précèdent" in stopped.summary
    assert (stopped.evidence["bracket_start_second"], stopped.evidence["bracket_end_second"]) == (96, 102)
    running = _goal(_rows(times, lambda t: 400 - t, 100))  # chrono qui suit la vidéo : direct prouvé
    close = _goal(_rows(range(0, 160, 3), lambda t: None, 100))  # images rapprochées : un ralenti aurait été vu
    for goal in (running, close):
        assert "replay_possible_before" not in goal.evidence and "ralenti sans mention" not in goal.summary
