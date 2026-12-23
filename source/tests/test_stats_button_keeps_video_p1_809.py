"""P1-809 : vidéo ET fichiers de stats choisis, puis bouton « Créer le match depuis les statistiques » (un seul formulaire,
deux boutons) : la vidéo était envoyée puis perdue sans un mot. Elle est maintenant gardée et analysée, comme avec
« Importer et analyser »."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from sqlalchemy import select  # noqa: E402

import video_action_routes  # noqa: E402
from db import SessionLocal  # noqa: E402
from models import Match  # noqa: E402
from tests.tiny_video import tiny_mp4

CSV = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,B,3,tir,arret\n"


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1809-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


@pytest.mark.parametrize("url", ["/stats/import/new", "/matches"])
def test_both_buttons_keep_video_and_statistics(monkeypatch, url):
    ran = []
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: ran.append(a))
    client, opponent = _client(), f"Adv {uuid.uuid4().hex[:6]}"
    r = client.post(url, data={"team_name": "Rouen", "category": "Women", "opponent": opponent, "duree_periode": "7"},
                    files=[("video_file", ("match.mp4", tiny_mp4(52), "video/mp4")), ("files", ("s.csv", CSV, "text/csv"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text[:800]
    with SessionLocal() as db:
        [match] = db.scalars(select(Match).where(Match.opponent == opponent))
        assert match.video_source == "upload" and match.video_path
        mid = match.id
    assert [a[0] for a in ran] == [mid]
    assert ",5,tir,but" in client.get(f"/matches/{mid}/statistiques.csv").text


def test_no_video_still_creates_a_match_without_video():
    client, opponent = _client(), f"Adv {uuid.uuid4().hex[:6]}"
    # Corps écrit comme un navigateur : champ vidéo affiché mais vide = « filename="" » (httpx ne sait pas l'envoyer).
    parts = [(f'name="{k}"', v.encode()) for k, v in {"team_name": "Rouen", "category": "Women", "opponent": opponent}.items()]
    parts += [('name="video_file"; filename=""\r\nContent-Type: application/octet-stream', b""),
              ('name="files"; filename="s.csv"\r\nContent-Type: text/csv', CSV)]
    body = b"".join(b"--XX\r\nContent-Disposition: form-data; " + h.encode() + b"\r\n\r\n" + v + b"\r\n" for h, v in parts)
    r = client.post("/stats/import/new", content=body + b"--XX--\r\n", follow_redirects=False,
                    headers={"Content-Type": "multipart/form-data; boundary=XX"})
    assert r.status_code == 303, r.text[:800]
    with SessionLocal() as db:
        assert db.scalar(select(Match).where(Match.opponent == opponent)).video_source == "none"
