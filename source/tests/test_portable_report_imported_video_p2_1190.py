"""P2-1190 : rapport exporté (/analysis/report.html, aussi 01_report du .zip) d'un match créé avec une VIDÉO IMPORTÉE
(fichier, une ou plusieurs parties) pas encore analysée : il disait « Vidéo identifiée mais non analysée … Le lien seul ne
permet pas d'observer le match » alors qu'aucun lien n'existe. Lien YouTube seul : avis inchangé (P1-326)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21190-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _set(match_id, **values):
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        for k, v in values.items():
            setattr(m, k, v)
        db.commit()


def test_imported_video_not_analysed_does_not_speak_of_a_link():
    client, match_id = _client_and_match()
    _set(match_id, video_path="uploads/1/match.mp4")
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert 'id="importedVideoNotAnalysed"' in text and "Vidéo importée mais non analysée" in text
    assert "Le lien seul" not in text and "Vidéo identifiée mais non analysée" not in text


def test_link_only_keeps_link_notice():
    client, match_id = _client_and_match()
    _set(match_id, video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert "Le lien seul ne permet pas" in text and 'id="importedVideoNotAnalysed"' not in text
