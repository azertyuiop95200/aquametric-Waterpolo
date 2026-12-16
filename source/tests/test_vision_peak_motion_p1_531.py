"""P1-531 : vidéo sans mouvement mesurable (plan figé sur l'eau, mire, tableau seul) — la page résultat disait
« aucun moment d'action n'est proposé » mais listait ~20 « Pic d'activité visuelle » (mouvement 0,00, confiance 68 %)
toutes les 4 s, tirés de la seule couleur de l'eau. Les pics exigent maintenant un mouvement mesurable, comme
``vision_baseline._interesting_moments`` (P1-378)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def _match_with_samples(samples):
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import VisionAnalysis, VisionSample

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1531-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        va = VisionAnalysis(match_id=match_id, duration_seconds=90, video_type="still_video_candidate")
        db.add(va)
        db.flush()
        for second, motion in samples:
            db.add(VisionSample(analysis_id=va.id, second=second, pool_ratio=0.9, motion_score=motion,
                                scene_change=0.0, active_score=0.68, action_score=0.23 + 0.46 * motion))
        db.commit()
    return match_id


def _peaks(match_id):
    import services.deep_analysis_sequences as deep
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        rows = deep.collect_sequence_targets(db, db.get(Match, match_id))
    return [r for r in rows if r.get("kind") == "vision_peak"]


def test_still_video_samples_give_no_activity_peak():
    match_id = _match_with_samples([(float(s), 0.0) for s in range(0, 90, 2)])
    assert _peaks(match_id) == []


def test_moving_samples_still_give_peaks():
    match_id = _match_with_samples([(10.0, 0.0), (30.0, 0.25), (60.0, 0.4)])
    peaks = _peaks(match_id)
    assert sorted(round(p["second"]) for p in peaks) == [30, 60]


def test_still_video_scan_proposes_no_active_window(tmp_path):
    from services.vision_baseline import scan_local_video
    from tests.test_static_video_no_activity_p1_378 import _write
    video = tmp_path / "static.mp4"
    _write(video, moving=False)
    result = scan_local_video(video, tmp_path / "ev", target_samples=20)
    assert result.video_type == "still_video_candidate"
    assert result.active_windows == [] and result.active_seconds_estimate == 0
    moving = tmp_path / "moving.mp4"
    _write(moving, moving=True)
    assert scan_local_video(moving, tmp_path / "ev2", target_samples=20).active_windows
