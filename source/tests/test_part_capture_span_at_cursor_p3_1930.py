"""P3-1930 (lacune du passage 632) : partie d'un lien YouTube capturée depuis son curseur (&t=465s) : la liste des parties de
la page résultat disait seulement « 1:30 lues », sans dire QUELLE portion de la partie (de 7:45 à 9:15) a été lue — on
pouvait croire le début de la partie mesuré."""
import json
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghik{q}" for q in range(1, 3))


def _setup(offset):
    from fastapi.testclient import TestClient
    from main import app
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, VisionAnalysis
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31930-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": LINKS, "input_device": "desktop"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 900})
    with SessionLocal() as db:
        vision = VisionAnalysis(match_id=mid, source_kind="browser_capture", duration_seconds=90.0, sample_count=10)
        auto = AutonomousAnalysis(match_id=mid, summary_json=json.dumps({"source_time_offset_seconds": offset}),
                                  observations_json="[]")
        db.add_all([vision, auto])
        db.flush()
        db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_a{uuid.uuid4().hex[:8]}", part=1, offset_s=0.0,
                                vision_id=vision.id, autonomous_id=auto.id))
        db.commit()
    page = client.get(f"/matches/{mid}/analysis/result").text
    return page.split('class="part-capture" data-part="1"', 1)[1].split("</div>", 1)[0]


def test_capture_au_curseur_dit_la_portion_lue():
    part1 = _setup(465.0)
    assert "1:30 lues (de 7:45 à 9:15 de la partie, capture ouverte au curseur du lien)" in part1, part1


def test_capture_depuis_le_debut_inchangee():
    part1 = _setup(0.0)
    assert "1:30 lues" in part1 and "de la partie, capture ouverte au curseur" not in part1, part1
