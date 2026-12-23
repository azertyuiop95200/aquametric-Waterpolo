"""P2-1225 : match en plusieurs liens YouTube — le bouton principal de capture (``#captureTabLink``) proposait « Capturer la
partie 1 » dès que la partie suivante n'était pas calée ou que toutes les parties étaient capturées, c.-à-d. de recapturer
une partie déjà capturée en la présentant comme l'étape suivante."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402
from services.youtube_parts import capture_button  # noqa: E402

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghik{q}" for q in range(1, 3))


def test_capture_button_logic():
    assert capture_button(7, []) is None
    none = [{"number": 1, "start_s": 0, "capture": None}, {"number": 2, "start_s": None, "capture": None}]
    assert capture_button(7, none)["href"].endswith("browser-capture?partie=1")
    late = [{"number": 1, "start_s": 0, "capture": {"x": 1}}, {"number": 2, "start_s": None, "capture": None}]
    b = capture_button(7, late)
    assert b["part"] is None and b["href"] == "/matches/7/analysis/result#youtubeParts" and "Partie 2 pas encore calée" in b["label"]
    ready = [{"number": 1, "start_s": 0, "capture": {"x": 1}}, {"number": 2, "start_s": 900, "capture": None}]
    assert capture_button(7, ready)["href"] == "/matches/7/analysis/browser-capture?partie=2"
    done = [{"number": 1, "start_s": 0, "capture": {"x": 1}}, {"number": 2, "start_s": 900, "capture": {"x": 2}}]
    b = capture_button(7, done)
    assert b["part"] is None and "Les 2 parties sont capturées" in b["label"] and "partie=1" not in b["href"]


def test_result_page_button_follows_captures():
    from fastapi.testclient import TestClient
    from main import app
    from match_stats_models import MatchCapturePart
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21225-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": LINKS, "input_device": "desktop"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    result = f"/matches/{mid}/analysis/result"

    def button(page):
        return page.split('id="captureTabLink"', 1)[1].split("</a>", 1)[0]

    assert "browser-capture?partie=1" in button(client.get(result).text)
    with SessionLocal() as db:
        db.add(MatchCapturePart(match_id=mid, session_id=f"b{mid}-1", part=1, offset_s=0.0))
        db.commit()
    b = button(client.get(result).text)
    assert "Partie 2 pas encore calée" in b and "browser-capture" not in b
    client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 900})
    assert "browser-capture?partie=2" in button(client.get(result).text)
    with SessionLocal() as db:
        db.add(MatchCapturePart(match_id=mid, session_id=f"b{mid}-2", part=2, offset_s=900.0))
        db.commit()
    b = button(client.get(result).text)
    assert "Les 2 parties sont capturées" in b and "browser-capture" not in b and "#youtubeParts" in b
