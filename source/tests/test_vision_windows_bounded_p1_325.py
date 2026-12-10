"""P1-325 : fenêtre de jeu probable « 00:00 → 00:20 · 20,8 s » sur une vidéo de 20 s — la dernière image
échantillonnée était prolongée d'une demi-période au-delà de la vidéo. Fenêtres bornées à la durée connue ;
page vision : pourcentages à la française (« 68 % » et non « 68.0 % »)."""
from pathlib import Path

from services.vision_baseline import FrameSignal, _group_windows


def _sig(second, active=0.7):
    return FrameSignal(second=second, pool_ratio=1.0, motion_score=0.0, scene_change=0.0, active_score=active,
                       action_score=0.2)


def test_windows_never_go_past_the_video_end():
    samples = [_sig(1.0 + 2.0 * i) for i in range(10)]  # 1, 3, …, 19 s ; période 2 s ; vidéo de 20 s
    bounded = _group_windows(samples, 2.0, duration=20.0)
    assert bounded == [{"start": 0.0, "end": 20.0, "duration": 20.0, "confidence": 0.7}]
    # Sans durée connue : comportement inchangé (demi-période de part et d'autre).
    assert _group_windows(samples, 2.0)[0]["end"] == 20.0
    assert _group_windows([_sig(1.0), _sig(19.5)], 2.0, duration=20.0)[-1]["end"] == 20.0
    assert _group_windows([_sig(19.5)], 2.0)[0]["end"] == 20.5


def test_all_visual_scans_pass_the_video_duration():
    root = Path(__file__).resolve().parents[1] / "services"
    for name in ("vision_baseline.py", "live_frame_match_analysis.py", "mosaic_match_analysis.py",
                 "report_first_visual.py"):
        text = (root / name).read_text(encoding="utf-8")
        calls = [line for line in text.splitlines() if "_group_windows(signals" in line]
        assert calls and all("duration=" in line for line in calls), name


def test_vision_page_percentages_use_french_decimals():
    html = (Path(__file__).resolve().parents[1] / "templates" / "vision.html").read_text(encoding="utf-8")
    assert "*100)|round(0)}}" not in html
    assert "dec(w.confidence*100, 0)" in html and "dec(m.score*100, 0)" in html



def test_vision_page_hides_zero_percent_scoreboard_zones_p2_226():
    """P2-226 : zones candidates du tableau à confiance arrondie à 0 % masquées (compte affiché), zones mal formées
    écartées au lieu de faire planter la page."""
    import json
    import os
    import uuid

    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient

    from db import SessionLocal
    from main import app
    from models import VisionAnalysis

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2226-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    zones = [{"name": "top_left", "x": 0.1, "y": 0.05, "score": 0.42},
             {"name": "bottom_right", "x": 0.8, "y": 0.9, "score": 0.001},
             {"name": "broken", "x": "?", "score": 0.9}, "junk"]
    with SessionLocal() as db:
        db.add(VisionAnalysis(match_id=match_id, scoreboard_candidates_json=json.dumps(zones)))
        db.commit()
    page = client.get(f"/matches/{match_id}/vision")
    assert page.status_code == 200, page.text[:500]
    assert "candidate 42 %" in page.text
    assert "candidate 0 %" not in page.text
    assert "1 zone(s) à confiance arrondie à 0 % masquée(s)" in page.text
