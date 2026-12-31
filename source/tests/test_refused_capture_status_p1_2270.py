"""P1-2270 : fin de capture refusée (capture trop courte : mauvais onglet partagé, arrêt immédiat).

Avant : la création de la session mettait le match en « browser_capture_running » et le refus (422) le laissait ainsi :
la page résultat annonçait « Rapport en cours de publication … se réactualise automatiquement » sans fin, même quand
le rapport d'une capture précédente était déjà là (sonde 667 : lien recapturé, recapture refusée).
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import Match

FORM = {"source_start_second": "0", "source_duration_seconds": "90", "playback_rate": "1", "parallel_segments": "1"}


def _match(client):
    email = f"refus-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "R", "email": email, "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": "A", "opponent": f"B{uuid.uuid4().hex[:5]}",
                                                  "competition": "F", "match_date": "2026-09-09",
                                                  "video_url": "https://www.youtube.com/watch?v=Guo_UU282pI"},
                    follow_redirects=False)
    return int(r.headers["location"].split("/matches/", 1)[1].split("/", 1)[0])


def _status(match_id):
    with SessionLocal() as db:
        return db.get(Match, match_id).status


def _short_capture(client, match_id):
    sid = client.post(f"/matches/{match_id}/analysis/browser-capture/session", data=FORM).json()["session_id"]
    assert _status(match_id) == "browser_capture_running"
    client.post(f"/matches/{match_id}/analysis/browser-capture/chunk", data={"session_id": sid, "index": "0"},
                files={"chunk": ("c.webm", b"x" * 1024, "video/webm")})
    return client.post(f"/matches/{match_id}/analysis/browser-capture/finish",
                       data=dict(FORM, session_id=sid, client_read_percent="100"))


def test_refused_recapture_gives_back_previous_report_status():
    client = TestClient(app)
    match_id = _match(client)
    with SessionLocal() as db:   # rapport d'une capture précédente déjà publié
        db.get(Match, match_id).status = "browser_capture_analyzed_partial"
        db.commit()
    r = _short_capture(client, match_id)
    assert r.status_code == 422 and "trop courte" in r.json()["detail"]
    assert _status(match_id) == "browser_capture_analyzed_partial"
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert "Rapport en cours de publication" not in page


def test_refused_first_capture_does_not_announce_a_publication():
    client = TestClient(app)
    match_id = _match(client)
    before = _status(match_id)
    r = _short_capture(client, match_id)
    assert r.status_code == 422
    assert _status(match_id) == before != "browser_capture_running"
    assert "Rapport en cours de publication" not in client.get(f"/matches/{match_id}/analysis/result").text


def test_refused_capture_leaves_another_running_capture_alone():
    client = TestClient(app)
    match_id = _match(client)
    other = client.post(f"/matches/{match_id}/analysis/browser-capture/session", data=FORM).json()["session_id"]
    assert other
    r = _short_capture(client, match_id)   # session ouverte pendant que l'autre tourne : statut précédent « en cours »
    assert r.status_code == 422
    assert _status(match_id) == "browser_capture_running"
