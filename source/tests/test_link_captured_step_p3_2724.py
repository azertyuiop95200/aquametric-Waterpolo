"""P3-2724 (sonde 712 `sonde_youtube_capture.py --avant-capture --feuilles juste --tableaux ecart --xml --duree 8`) : lien
YouTube unique déjà capturé et analysé — l'étape 1 disait encore « Lien enregistré. » et le bouton « Analyser le lien », comme
si rien n'avait été fait."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402
from models import Match  # noqa: E402


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p32724-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _status(mid, status):
    with SessionLocal() as db:
        m = db.get(Match, mid)
        m.status = status
        db.commit()


def test_lien_capture_et_analyse():
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": "https://youtu.be/abcdefghij1", "input_device": "desktop"},
                    follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="linkCaptured"' not in page and "Analyser le lien (partage d’onglet, sur ordinateur)" in page
    _status(mid, "browser_capture_analyzed_partial")
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "Lien enregistré, capturé par partage d’onglet et analysé (analyse partielle)" in page
    assert "Capturer de nouveau le lien (partage d’onglet, sur ordinateur)" in page
    _status(mid, "browser_capture_analyzed")
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "capturé par partage d’onglet et analysé :" in page and "(analyse partielle)" not in page
