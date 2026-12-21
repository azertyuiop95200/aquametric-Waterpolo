"""P1-855 / P1-856 (lien YouTube) : le rapport couvre TOUTE la lecture, pas seulement ses 12 premières minutes."""
import json

import pytest

import capture_turbo_routes_v7 as v7
from services import live_frame_match_analysis as live
from services import mosaic_match_analysis as mosaic


def _play(root, minutes, every=3.0, state=None):
    """Images envoyées par la page pendant la lecture (une toutes les 3 s), comme ``turbo_progress_frame``."""
    state, timeline = state if state is not None else {}, []
    for k in range(int(minutes * 60 / every)):
        wall, before = 2 + k * every, int(state.get("saved_live_frames") or 0)
        v7._persist_live_frame(root, b"i" * 2048, state, wall)
        if int(state.get("saved_live_frames") or 0) > before:
            timeline = v7.thin_live_frames(root, state, timeline + [{"index": before, "wall_second": wall}])
    state["v13_live_frame_timeline"] = timeline
    return state


@pytest.mark.parametrize("minutes", [10, 30, 60, 90, 180])
def test_frames_cover_the_whole_playback(tmp_path, minutes):
    state = _play(tmp_path, minutes)
    state["expected_capture_seconds"] = minutes * 60
    records = live._timeline_records(tmp_path, state)
    walls = [r["wall_second"] for r in records]
    assert walls[0] == 2 and walls[-1] > minutes * 60 - 30  # avant : dernière image à 12 min
    assert max(b - a for a, b in zip(walls, walls[1:])) <= 24 + 1e-6
    assert len(records) <= v7.MAX_LIVE_FRAMES
    assert len(list((tmp_path / "live_frames").iterdir())) == len(records)  # les images retirées ne restent pas sur le disque
    assert live.live_frame_coverage(tmp_path, state)["coverage_ratio"] > 0.98


def test_a_default_turbo_capture_keeps_every_frame(tmp_path):
    state = _play(tmp_path, 10)  # 80 min de match en 4 parties simultanées x2
    assert len(state["v13_live_frame_timeline"]) == 200 and "live_frame_gap_seconds" not in state


def test_route_keeps_frames_until_the_end(monkeypatch):
    from tests.test_browser_capture_v13_fast_finalization import _create_match, _jpeg, client
    from analysis_product_routes import CAPTURE_SESSION_ROOT
    for module in ("capture_turbo_routes", "capture_turbo_routes_v7"):
        monkeypatch.setattr(f"{module}.ocr_available", lambda: False)
    monkeypatch.setattr(v7, "MAX_LIVE_FRAMES", 6)
    match = _create_match()
    session = client.post(f"/matches/{match}/analysis/browser-capture/session", data={
        "source_start_second": "0", "source_duration_seconds": "75", "playback_rate": "1", "parallel_segments": "1"},
    ).json()["session_id"]
    frame = _jpeg()
    for wall in range(0, 75, 3):
        assert client.post(f"/matches/{match}/analysis/browser-capture/frame", data={"session_id": session, "wall_second": str(wall)},
                           files={"frame": ("p.jpg", frame, "image/jpeg")}).status_code == 200
    root = next(CAPTURE_SESSION_ROOT.glob(f"u*_m{match}_{session}"))
    state = json.loads((root / "progress.json").read_text(encoding="utf-8"))
    records = live._timeline_records(root, state)
    assert 3 <= len(records) <= 6 and records[-1]["wall_second"] >= 63
    assert len({r["index"] for r in records}) == len(records)


@pytest.mark.parametrize("n", [0, 1, 2, 3, 7, 8, 240])
def test_spread_order_reads_everything_once_and_the_ends_first(n):
    order = mosaic.spread_order(list(range(n)))
    assert sorted(order) == list(range(n))
    if n == 240:
        for budget in (16, 60, 120):  # temps épuisé après ``budget`` lectures : chaque quart du match est lu
            read = order[:budget]
            assert all(any(q * 60 <= i < (q + 1) * 60 for i in read) for q in range(4))
            assert max(b - a for a, b in zip(sorted(read), sorted(read)[1:])) <= 2 * 256 / budget


def test_slow_reading_still_covers_the_end_of_the_match(tmp_path, monkeypatch):
    """Lecture du tableau si lente que le temps imparti n'en permet qu'une partie."""
    import numpy as np
    from types import SimpleNamespace
    state = _play(tmp_path, 60)
    clock = {"t": 0.0}
    monkeypatch.setattr(live.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(live, "ocr_available", lambda: True)
    monkeypatch.setattr(live.cv2, "imread", lambda *_a: np.zeros((72, 128, 3), np.uint8))

    def slow(_image):
        clock["t"] += 4
        return "Q1 7:30 2 1", .9
    monkeypatch.setattr(live, "ocr_image", slow)
    rows, meta = live._focused_ocr_from_live_frames(
        live._timeline_records(tmp_path, state), [SimpleNamespace(name="r", x=0, y=0, w=1, h=.2)], source_duration=3600,
        playback_rate=1, segments=1, moments=[], max_samples=240, budget_seconds=180)
    seconds = [row["second"] for row in rows]
    assert meta["budget_exhausted"] and seconds == sorted(seconds)  # la suite de l'analyse suppose l'ordre du match
    assert seconds[-1] > 3300  # avant : rien après la 11e minute


def test_focus_moments_never_push_the_end_out_of_the_plan():
    targets = mosaic._ocr_target_seconds(3600, 24, [60 + 30 * k for k in range(16)])
    assert targets == sorted(targets) and len(targets) <= 24 and targets[-1] > 3590  # avant : arrêt vers 450 s


def test_published_capture_finds_the_goals_of_the_whole_match(monkeypatch):
    """P0-857 : 40 min de lecture x1, un but toutes les 5 min environ. Avant : 10 lectures du tableau au plus pour tout le
    match (plafond posé par ``priority_analysis_routes``), un seul but candidat sur 7."""
    from types import SimpleNamespace

    import cv2
    import numpy as np
    from sqlalchemy import select

    import capture_turbo_routes_v16 as v16
    import main  # noqa: F401  (installe les routes et leurs réglages, comme le serveur)
    from analysis_product_routes import CAPTURE_SESSION_ROOT
    from db import SessionLocal
    from models import AutonomousAnalysis, AutonomousEventCandidate
    from tests.test_analysis_resume_p1_849 import _get, _job
    from models import Match
    goals = [150, 460, 700, 1000, 1300, 1700, 2100]
    match, _ = _job(status="complete")
    root = CAPTURE_SESSION_ROOT / f"u{_get(Match, match).owner_id}_m{match}_{'0' * 31}a"
    root.mkdir(parents=True)
    noise = np.random.default_rng(0).integers(0, 6, (180, 320, 3), dtype=np.uint8)

    def picture(second):  # nombre de buts écrit dans la couleur du bandeau
        image = noise.copy()
        image[:40] = 20 + 25 * sum(second >= g for g in goals)
        return cv2.imencode(".jpg", image)[1].tobytes()
    state, timeline = {"status": "partial", "source_duration_seconds": 2400, "playback_rate": 1, "parallel_segments": 1,
                       "expected_capture_seconds": 2400, "read_percent": 99}, []
    for wall in range(2, 2400, 3):
        before = int(state.get("saved_live_frames") or 0)
        v7._persist_live_frame(root, picture(wall), state, wall)
        timeline = v7.thin_live_frames(root, state, timeline + [{"index": before, "wall_second": wall}])
    state["v13_live_frame_timeline"] = timeline
    v7._write_state(root, state)
    v16._write_report_marker(root, {**state, "enrichment_status": "queued"})
    monkeypatch.setattr(live, "ocr_available", lambda: True)
    monkeypatch.setattr(live, "_scoreboard_candidates", lambda _f: [SimpleNamespace(name="r", x=0, y=0, w=1, h=.2)])
    monkeypatch.setattr(live, "asdict", lambda roi: vars(roi))
    monkeypatch.setattr(live, "ocr_image", lambda image: (f"ROUEN {round((float(image[:20].mean()) - 20) / 25)} - 0 NICE Q1", .95))
    v16._verify_after_publish(match, str(root), 0, 2400, 1, 1)
    with SessionLocal() as db:
        run = db.scalar(select(AutonomousAnalysis).where(AutonomousAnalysis.match_id == match).order_by(AutonomousAnalysis.id.desc()))
        assert len(json.loads(run.observations_json)) > 200
        found = sorted(c.second for c in db.scalars(select(AutonomousEventCandidate).where(
            AutonomousEventCandidate.match_id == match, AutonomousEventCandidate.event_type == "goal_candidate_home")))
    assert len(found) == len(goals) and all(0 <= f - g <= 7 for f, g in zip(found, goals))  # images toutes les 6 s (P1-859)


@pytest.mark.parametrize("segments,rate", [(1, 1), (4, 2)])
def test_capture_stopped_early_uses_every_reading(tmp_path, monkeypatch, segments, rate):
    """P2-861 : 20 min de lecture sur 80 prévues ; les lectures servent toutes à ce qui a été vu, aux bons instants."""
    import numpy as np
    from types import SimpleNamespace
    state = _play(tmp_path, 20)
    monkeypatch.setattr(live, "ocr_available", lambda: True)
    monkeypatch.setattr(live.cv2, "imread", lambda *_a: np.zeros((72, 128, 3), np.uint8))
    monkeypatch.setattr(live, "ocr_image", lambda _i: ("Q1 7:30 2 1", .9))
    total = 80 * 60 * segments * rate
    rows, meta = live._focused_ocr_from_live_frames(
        live._timeline_records(tmp_path, state), [SimpleNamespace(name="r", x=0, y=0, w=1, h=.2)], source_duration=total,
        playback_rate=rate, segments=segments, moments=[], max_samples=240)
    assert meta["targets"] >= 230  # avant : 60
    span = total / segments
    for part in range(segments):
        seen = [row["second"] - part * span for row in rows if row["segment"] == part]
        assert len(seen) >= 50 and min(seen) >= 0 and 1100 * rate < max(seen) <= 1200 * rate
