"""P1-337 : la limite « aucune lecture du score ou du chrono » ne contredit plus les lectures du tableau affichées."""
import json
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import AutonomousAnalysis, Match, VisionAnalysis
from services.analysis_product import SCOREBOARD_NOT_READ_NOTE, SCOREBOARD_READ_NOTE, analysis_snapshot


def _match_with(observations):
    client = TestClient(app)
    client.post("/register", data={"name": "L", "email": f"lim-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_source, match.video_path = "upload", f"u1_t1_m{match_id}_lim.mp4"
        db.add(VisionAnalysis(match_id=match_id, duration_seconds=120, sample_count=10, source_kind="upload",
                              limitations_json=json.dumps(["Autre limite.", SCOREBOARD_NOT_READ_NOTE],
                                                          ensure_ascii=False)))
        db.commit()
        db.add(AutonomousAnalysis(match_id=match_id, observations_json=json.dumps(observations),
                                  summary_json=json.dumps({"source_video": f"u1_t1_m{match_id}_lim.mp4"})))
        db.commit()
        return analysis_snapshot(db, db.get(Match, match_id))["vision"]["limitations"]


def test_limitation_follows_scoreboard_reads():
    read = _match_with([{"second": 13.3, "raw_text": "HOME 3 - 2 AWAY Q2 7:45", "ocr_confidence": 0.93}])
    assert SCOREBOARD_READ_NOTE in read and SCOREBOARD_NOT_READ_NOTE not in read and "Autre limite." in read
    unread = _match_with([])
    assert SCOREBOARD_NOT_READ_NOTE in unread and SCOREBOARD_READ_NOTE not in unread
