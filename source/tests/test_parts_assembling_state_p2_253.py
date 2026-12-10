"""P2-253 : pendant l'assemblage de plusieurs fichiers vidéo (tâche de fond), la page résultat ne dit plus
« Aucune vidéo » ; un assemblage échoué le dit et propose de réimporter."""
import uuid

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import AnalysisJob, Match


def _client():
    client = TestClient(app)
    email = f"p2253-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "E", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    return client


def _pending_match(monkeypatch):
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **kw: None)  # assemblage pas encore fait
    client = _client()
    r = client.post("/matches", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files=[("video_file", ("Q1.mp4", b"\x00\x00\x00\x18ftypmp42-un", "video/mp4")),
                           ("video_file", ("Q2.mp4", b"\x00\x00\x00\x18ftypmp42-deux", "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])


def test_result_page_while_parts_are_assembled(monkeypatch):
    client, match_id = _pending_match(monkeypatch)
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        assert m.video_source == "upload" and not m.video_path
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="partsAssembling"' in html
    assert "Aucune vidéo : facultatif" not in html
    assert "assemblage des fichiers vidéo en cours" in html
    assert "pas encore de données (importe ou capture la vidéo)" not in html


def test_result_page_after_failed_assembly(monkeypatch):
    client, match_id = _pending_match(monkeypatch)
    with SessionLocal() as db:
        db.get(Match, match_id).status = "analysis_failed"
        for job in db.query(AnalysisJob).filter(AnalysisJob.match_id == match_id):
            job.status, job.message = "failed", "Assemblage impossible : flux illisible"
        db.commit()
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="partsAssemblyFailed"' in html and 'id="partsAssembling"' not in html
    assert f'action="/matches/{match_id}/video/attach"' in html
