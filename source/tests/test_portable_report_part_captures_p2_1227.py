"""P2-1227 : rapport portable d'un match en plusieurs liens YouTube — il listait les liens des parties sans dire lesquelles
avaient été capturées / analysées, ni quelles parties couvraient réellement les moments automatiques du rapport."""
import json
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghij{q}" for q in range(1, 4))


def _marker(session_id, status):
    from analysis_product_routes import CAPTURE_SESSION_ROOT
    root = CAPTURE_SESSION_ROOT / session_id
    root.mkdir(parents=True, exist_ok=True)
    (root / ".v16-report-ready.json").write_text(json.dumps({"report_ready": True, "enrichment_status": status}),
                                                 encoding="utf-8")


def _status(page, number):
    return page.split(f'class="part-capture-status" data-part="{number}"', 1)[1].split("</small>", 1)[0]


def test_portable_report_states_capture_of_each_part():
    from fastapi.testclient import TestClient
    from main import app
    from match_stats_models import MatchCapturePart
    from models import VisionAnalysis
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21227-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": LINKS, "input_device": "desktop"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    report = f"/matches/{mid}/analysis/report.html"

    # Aucune capture : chaque partie « non capturée — non mesurée, pas zéro ».
    page = client.get(report).text
    assert 'id="youtubePartsReport"' in page
    for n in (1, 2, 3):
        assert "partie non capturée — non mesurée, pas zéro" in _status(page, n)
    assert "Aucune partie n’a encore été capturée partie par partie" in page

    client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 900})
    client.post(f"/api/matches/{mid}/youtube/parts/2/duration", json={"duration_s": 900})
    tag = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        vision = VisionAnalysis(match_id=mid, source_kind="browser_capture", duration_seconds=880.0, sample_count=10)
        db.add(vision)
        db.flush()
        db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_a{tag}", part=1, offset_s=0.0, vision_id=vision.id))
        db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_b{tag}", part=2, offset_s=900.0))
        db.commit()
    _marker(f"u0_m{mid}_b{tag}", "complete")

    page = client.get(report).text
    p1, p2, p3 = (_status(page, n) for n in (1, 2, 3))
    assert "capture analysée" in p1 and "14:40 lues" in p1 and "0 candidat automatique à vérifier" in p1
    assert "capture terminée sans aucune mesure — non mesurée, pas zéro" in p2
    assert "partie non capturée" in p3
    coverage = page.split('id="youtubePartsCoverage"', 1)[1].split("</p>", 1)[0]
    # La dernière analyse vient de la capture de la partie 1 : l'agrégat couvre la partie 1 seulement.
    assert "agrègent la dernière capture analysée des parties 1" in coverage
    assert "parties 2, 3 non couvertes : non mesurées, pas zéro" in coverage
    assert "candidats à vérifier" in coverage
