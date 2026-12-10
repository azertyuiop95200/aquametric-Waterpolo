"""P2-250 : les liens « ▶ » des chronologies arrivent sur la page du match (``#t=`` = instant de la vidéo assemblée).
Pour un match importé en plusieurs fichiers, la page n'indiquait pas les fichiers : liste des fichiers (début, saut) et
indicateur du fichier / instant local en lecture ; rien pour un seul fichier."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import analysis_result_clean_v2 as page
from main import app


def _client_and_match():
    client = TestClient(app)
    r = client.post("/register", data={"name": "D", "email": f"d-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                "category": "Men"},
                    files={"files": ("q.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n", "text/csv")},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        m.video_path, m.video_source = "fake.mp4", "upload"
        db.commit()
    return client, match_id


def test_detail_page_lists_files_and_live_indicator(monkeypatch):
    client, match_id = _client_and_match()
    parts = [{"index": 1, "name": "P1.mp4", "offset": 0.0, "duration": 30.0},
             {"index": 2, "name": "P2.mp4", "offset": 30.0, "duration": 31.0}]
    monkeypatch.setattr(page, "_video_parts", lambda match: parts)
    html = client.get(f"/matches/{match_id}").text
    assert 'id="videoParts"' in html and "Fichier 2 (P2.mp4) : début à 0:30" in html
    assert 'data-second="30.0"' in html and 'id="filePartInfo"' in html
    monkeypatch.setattr(page, "_video_parts", lambda match: parts[:1])
    assert 'id="videoParts"' not in client.get(f"/matches/{match_id}").text
