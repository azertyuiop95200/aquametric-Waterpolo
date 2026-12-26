"""P2-1476 : lien YouTube + fichier de stats envoyés ensemble (« Analyser sur ordinateur », confirmation P2-219
acceptée) → page Statistiques. Avant : aucun mot sur la vidéo du lien non analysée ni lien vers la capture par partage
d'onglet (seul « ← Retour au match » y menait). L'avis disparaît dès qu'une capture a été faite et n'apparaît jamais
pour un match sans lien."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import Match

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n3,4:00,B,9,tir,but\n"


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21476-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _create(client, **extra):
    data = {"team_name": "Granville", "category": "Women", "opponent": "Lille", **extra}
    r = client.post("/stats/import/new", files=[("files", ("ev.csv", CSV.encode(), "text/csv"))], data=data,
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2]), r.headers["location"]


def test_lien_non_analyse_dit_avec_le_lien_de_capture():
    client = _client()
    match_id, location = _create(client, video_url="https://youtu.be/AAAAAAAAAAA")
    html = client.get(location).text
    assert 'id="linkNotAnalysed"' in html
    assert "Vidéo du lien pas encore analysée" in html
    assert f'href="/matches/{match_id}/analysis/browser-capture"' in html
    assert "2 événements retenus" in html                       # le résumé de l'import reste là
    # capture faite (analysée ou en échec) : plus d'avis
    with SessionLocal() as db:
        db.get(Match, match_id).status = "browser_capture_analyzed"
        db.commit()
    assert 'id="linkNotAnalysed"' not in client.get(f"/matches/{match_id}/statistiques").text


def test_match_en_plusieurs_liens_capture_de_la_partie_1():
    client = _client()
    match_id, location = _create(client, video_url="https://youtu.be/AAAAAAAAAAA",
                                 extra_video_urls="https://youtu.be/BBBBBBBBBBB")
    assert f'href="/matches/{match_id}/analysis/browser-capture?partie=1"' in client.get(location).text


def test_sans_lien_aucun_avis():
    client = _client()
    _, location = _create(client)
    assert 'id="linkNotAnalysed"' not in client.get(location).text
