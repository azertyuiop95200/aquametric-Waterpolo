"""P2-1263 : « Nouvelle analyse » avec une vidéo (ou un lien) SANS fichier de stats : la durée de période et la longueur
du terrain choisies étaient ignorées (enregistrées seulement avec un fichier de stats) ; un match à 4 × 7 min était codé et
analysé en 4 × 8 (début de période absent jamais signalé, P2-1261). Elles sont désormais enregistrées ; une valeur
invalide refuse la création comme avec un fichier de stats."""
import re
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from db import SessionLocal
from main import app
from match_stats_models import MatchPoolSettings, MatchStatSettings
from models import Match
from tests.tiny_video import tiny_mp4


def _client(monkeypatch):
    import premium_ingest_routes
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **kw: None)
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **kw: None)
    monkeypatch.setattr(premium_ingest_routes, "_run_remote_reference", lambda *a, **kw: None)
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p21263-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    return client


def _settings(mid):
    with SessionLocal() as db:
        per = db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == mid))
        pool = db.scalar(select(MatchPoolSettings).where(MatchPoolSettings.match_id == mid))
        return (per.period_s if per else None), (pool.length_m if pool else None)


def test_video_only_keeps_period_and_pool_length(monkeypatch):
    client = _client(monkeypatch)
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "duree_periode": "7",
                                      "longueur_terrain": "25"},
                    files={"video_file": ("match.mp4", tiny_mp4(40), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    assert _settings(mid) == (420, 25.0)
    # la page de codage reprend la durée réglée
    assert re.search(r'<option value="7" selected>7 min', client.get(f"/matches/{mid}/codage").text)


def test_link_only_keeps_period_and_default_creates_nothing(monkeypatch):
    client = _client(monkeypatch)
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "duree_periode": "6",
                                      "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert _settings(int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))) == (360, None)
    # « 8 min (seniors) » = valeur vide : aucun réglage enregistré (défaut, P2-1262)
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "duree_periode": "",
                                      "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, follow_redirects=False)
    assert _settings(int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))) == (None, None)


def test_invalid_setting_refuses_creation(monkeypatch):
    client = _client(monkeypatch)
    with SessionLocal() as db:
        before = db.scalar(select(func.count(Match.id)))
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "longueur_terrain": "5"},
                    files={"video_file": ("match.mp4", tiny_mp4(41), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 400
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Match.id))) == before


def test_form_says_settings_apply_to_video_only(monkeypatch):
    client = _client(monkeypatch)
    page = client.get("/matches/new").text
    assert "Durée des périodes et longueur du terrain (comptent aussi pour une vidéo ou un lien seuls)" in page
