"""P2-249 : page de codage d'un match importé en plusieurs fichiers vidéo — aucune indication du fichier en cours :
l'instant « 0:35 » de la vidéo assemblée ne disait pas qu'on était à 0:05 du 2ᵉ fichier. Boutons « Fichier n » (saut au
début du fichier) et indicateur du fichier / instant local ; rien pour une vidéo d'un seul fichier."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import match_stats_routes
from main import app


def _client():
    client = TestClient(app)
    r = client.post("/register", data={"name": "C", "email": f"c-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    return client


def _match(client):
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                "category": "Men"},
                    files={"files": ("q.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n", "text/csv")},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def test_file_parts_shown_on_coding_page(monkeypatch):
    client = _client()
    match_id = _match(client)
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        m.video_path, m.video_source = "fake.mp4", "upload"
        db.commit()
    parts = [{"index": 1, "name": "P1.mp4", "offset": 0.0, "duration": 30.0, "kind": "fichier"},
             {"index": 2, "name": "P2.mp4", "offset": 30.0, "duration": 31.0, "kind": "fichier"}]
    monkeypatch.setattr(match_stats_routes, "_assembled_video_parts", lambda db, match: parts)
    page = client.get(f"/matches/{match_id}/codage").text
    assert 'id="fileParts"' in page and 'data-file-offset="30.0"' in page and 'title="P2.mp4"' in page
    monkeypatch.setattr(match_stats_routes, "_assembled_video_parts", lambda db, match: parts[:1])
    assert 'id="fileParts"' not in client.get(f"/matches/{match_id}/codage").text


def test_youtube_parts_are_not_listed_as_files(monkeypatch):
    client = _client()
    match_id = _match(client)
    monkeypatch.setattr(match_stats_routes, "_assembled_video_parts", lambda db, match: [
        {"index": 1, "offset": 0.0, "kind": "partie"}, {"index": 2, "offset": 600.0, "kind": "partie"}])
    assert 'id="fileParts"' not in client.get(f"/matches/{match_id}/codage").text
