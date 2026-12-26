"""P2-1226 : match en plusieurs liens YouTube — une partie dont la capture s'est TERMINÉE sans aucune analyse (rien mesuré)
était comptée « capturée » (« Les N parties sont capturées », jamais proposée à la recapture), et une capture plus récente
sans analyse masquait sur la page la capture analysée précédente (que le rapport agrégé continuait d'utiliser)."""
import json
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402
from services.youtube_parts import capture_button, next_capture_step  # noqa: E402

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghij{q}" for q in range(1, 3))


def test_finished_empty_capture_is_next_step():
    parts = [{"number": 1, "start_s": 0, "capture": {"analysed": True}},
             {"number": 2, "start_s": 900, "capture": {"analysed": False, "finished_empty": True}}]
    assert next_capture_step(parts) == {"number": 2, "ready": True, "retry": True}
    b = capture_button(7, parts)
    assert b["href"] == "/matches/7/analysis/browser-capture?partie=2" and "Recapturer la partie 2" in b["label"]
    # Capture sans analyse mais pas terminée (ou état inconnu) : toujours comptée capturée (analyse peut-être en cours).
    parts[1]["capture"] = {"analysed": False, "finished_empty": False}
    assert next_capture_step(parts) is None
    assert "Les 2 parties sont capturées" in capture_button(7, parts)["label"]


def _marker(session_id, status):
    from analysis_product_routes import CAPTURE_SESSION_ROOT
    root = CAPTURE_SESSION_ROOT / session_id
    root.mkdir(parents=True, exist_ok=True)
    (root / ".v16-report-ready.json").write_text(json.dumps({"report_ready": True, "enrichment_status": status}),
                                                 encoding="utf-8")


def test_result_page_empty_capture_offered_again_and_older_analysis_kept():
    from fastapi.testclient import TestClient
    from main import app
    from match_stats_models import MatchCapturePart
    from models import VisionAnalysis
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21226-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": LINKS, "input_device": "desktop"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 900})
    result = f"/matches/{mid}/analysis/result"
    tag = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        vision = VisionAnalysis(match_id=mid, source_kind="browser_capture", duration_seconds=880.0, sample_count=10)
        db.add(vision)
        db.flush()
        db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_a{tag}", part=1, offset_s=0.0, vision_id=vision.id))
        db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_b{tag}", part=2, offset_s=900.0))
        db.commit()

    def button(page):
        return page.split('id="captureTabLink"', 1)[1].split("</a>", 1)[0]

    # Partie 2 sans analyse, session sans marqueur (en cours / inconnue) : comportement d'avant.
    page = client.get(result).text
    assert "Les 2 parties sont capturées" in button(page)
    assert "analyse en cours ou sans mesure" in page
    # Session de la partie 2 terminée sans aucune analyse : à recapturer.
    _marker(f"u0_m{mid}_b{tag}", "complete")
    page = client.get(result).text
    assert "Recapturer la partie 2" in button(page) and "browser-capture?partie=2" in button(page)
    assert "Capture terminée sans aucune mesure" in page
    assert 'id="nextPartCapture"' in page and "Recapturer la partie 2 (capture précédente sans mesure)" in page
    # Nouvelle capture de la partie 1 terminée sans analyse : la capture analysée précédente reste affichée.
    with SessionLocal() as db:
        db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_c{tag}", part=1, offset_s=0.0))
        db.commit()
    _marker(f"u0_m{mid}_c{tag}", "failed")
    page = client.get(result).text
    part1 = page.split('class="part-capture" data-part="1"', 1)[1].split("</div>", 1)[0]
    assert "Capture analysée" in part1 and "14:40 lues" in part1
    assert "La capture la plus récente de cette partie n’a produit aucune mesure" in part1
