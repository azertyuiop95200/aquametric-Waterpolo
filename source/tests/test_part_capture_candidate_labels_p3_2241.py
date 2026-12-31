"""P3-2241 (sonde 664) : la liste des parties d'un lien YouTube (page résultat) donnait les candidats de chaque capture
avec leurs codes bruts (« 2:02 (match) · goal_candidate_home · MODERATE · candidat à vérifier »)."""
import json
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghik{q}" for q in range(1, 3))


def test_part_candidates_translated():
    from fastapi.testclient import TestClient
    from main import app
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, AutonomousEventCandidate, VisionAnalysis
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p32241-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": LINKS, "input_device": "desktop"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 900})
    with SessionLocal() as db:
        vision = VisionAnalysis(match_id=mid, source_kind="browser_capture", duration_seconds=90.0, sample_count=10)
        auto = AutonomousAnalysis(match_id=mid, observations_json="[]")
        db.add_all([vision, auto])
        db.flush()
        db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=mid, second=32.0, event_type="goal_candidate_home",
                                        confidence_score=0.6, confidence_label="MODERATE", evidence_json=json.dumps({})))
        db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_a{uuid.uuid4().hex[:8]}", part=1, offset_s=0.0,
                                vision_id=vision.id, autonomous_id=auto.id))
        db.commit()
    work = client.get(f"/match-analysis/{mid}").text  # ancien espace d'analyse : mêmes codes bruts
    assert "goal_candidate_home" not in work and "goal candidate home" not in work and ">MODERATE<" not in work
    assert "But candidat — score de gauche du bandeau (à vérifier)" in work and "Confiance modérée" in work
    page = client.get(f"/matches/{mid}/analysis/result").text
    part1 = page.split('class="part-capture" data-part="1"', 1)[1].split("</div>", 1)[0]
    assert "goal_candidate_home" not in part1 and "MODERATE" not in part1, part1
    assert "But candidat — score de gauche du bandeau · Confiance modérée · candidat à vérifier" in part1, part1
    assert part1.split("<li>", 1)[1].count("vérifier") == 1, part1
