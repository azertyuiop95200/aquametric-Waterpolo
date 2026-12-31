"""P3-2250 (lacune 664) : lien YouTube dont la partie 2 remontre la partie 1 : la liste des parties (page résultat) donnait le
candidat de but de la partie 2 comme un nouveau but, sans dire que le même changement de score était déjà vu en partie 1."""
import json
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghik{q}" for q in range(1, 3))


def _goal(auto, mid, second, before, after):
    from models import AutonomousEventCandidate
    return AutonomousEventCandidate(analysis_id=auto.id, match_id=mid, second=second, event_type="goal_candidate_home",
                                    confidence_score=0.6, confidence_label="MODERATE",
                                    evidence_json=json.dumps({"side": "home", "before": before, "after": after}))


def test_repeated_goal_in_later_part_said():
    from fastapi.testclient import TestClient
    from main import app
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, VisionAnalysis
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p32250-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": LINKS, "input_device": "desktop"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 90})
    with SessionLocal() as db:
        for part, goals in ((1, [(30.0, [0, 0], [1, 0])]), (2, [(30.0, [0, 0], [1, 0]), (70.0, [1, 0], [2, 0])])):
            vision = VisionAnalysis(match_id=mid, source_kind="browser_capture", duration_seconds=90.0, sample_count=10)
            auto = AutonomousAnalysis(match_id=mid, observations_json="[]")
            db.add_all([vision, auto])
            db.flush()
            for g in goals:
                db.add(_goal(auto, mid, *g))
            db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_a{uuid.uuid4().hex[:8]}", part=part,
                                    offset_s=0.0 if part == 1 else 90.0, vision_id=vision.id, autonomous_id=auto.id))
        db.commit()
    page = client.get(f"/matches/{mid}/analysis/result").text
    part1 = page.split('class="part-capture" data-part="1"', 1)[1].split("</div>", 1)[0]
    part2 = page.split('class="part-capture" data-part="2"', 1)[1].split("</div>", 1)[0]
    assert "déjà vu dans la partie" not in part1, part1
    items = part2.split("<li>")[1:]
    assert len(items) == 2, part2
    assert "même changement de score (0-0 → 1-0) déjà vu dans la partie 1 : le même but revu" in items[0], part2
    assert "déjà vu" not in items[1], part2  # 1-0 → 2-0 : nouveau changement, rien dit


def test_mark_helper_ignores_same_part_and_non_goals():
    from analysis_result_clean_v2 import _candidate_score_change, _mark_parts_repeated_changes
    assert _candidate_score_change(json.dumps({"side": "home", "before": [0, 0], "after": [1, 0]})) == (0, 0, 1, 0)
    assert _candidate_score_change("{}") is None and _candidate_score_change("pas du json") is None
    parts = {1: {"candidates": [{"event_type": "goal_candidate_home", "score_change": (0, 0, 1, 0)},
                                {"event_type": "goal_candidate_home", "score_change": (0, 0, 1, 0)}]},
             2: {"candidates": [{"event_type": "shot_candidate", "score_change": (0, 0, 1, 0)}]}}
    _mark_parts_repeated_changes(parts)
    assert not any(c.get("repeat_of_part") for p in parts.values() for c in p["candidates"])
