"""P2-1250 : parties ajoutées à une vidéo déjà importée (« Ajouter des parties ») — pendant l'assemblage, l'étape 1 de
la page résultat disait seulement « Fichier vidéo importé. » avec le tableau des parties d'AVANT (ajout pris pour perdu,
constaté dans une sonde Chromium iPhone 13) ; un ajout en échec (« Ajout impossible : … ») n'était écrit nulle part."""
import uuid

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import AnalysisJob, Match


def _match_with_video(monkeypatch):
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **kw: None)
    monkeypatch.setattr(video_action_routes, "append_parts_background", lambda *a, **kw: None)  # assemblage pas encore fait
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p21250-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/video/attach",
                    files={"video_file": ("Q1.mp4", b"\x00\x00\x00\x18ftypmp42-un-" + uuid.uuid4().bytes, "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:  # analyse de la vidéo jointe terminée
        db.get(Match, match_id).status = "analysis_complete"
        for job in db.query(AnalysisJob).filter(AnalysisJob.match_id == match_id):
            job.status, job.message = "complete", "Traitement terminé."
        db.commit()
    return client, match_id


def test_append_in_progress_is_announced(monkeypatch):
    client, match_id = _match_with_video(monkeypatch)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="partsAppending"' not in html and 'id="partsAppendFailed"' not in html
    r = client.post(f"/matches/{match_id}/video/append", data={"position": "fin"},
                    files={"video_file": ("Q2.mp4", b"\x00\x00\x00\x18ftypmp42-deux-" + uuid.uuid4().bytes, "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="partsAppending"' in html
    assert "Analyse en attente : ajout des nouvelles parties vidéo" in html
    with SessionLocal() as db:  # tâche de fond partie : message « Ajout de 1 partie… »
        job = db.query(AnalysisJob).filter(AnalysisJob.match_id == match_id).order_by(AnalysisJob.id.desc()).first()
        job.status, job.message = "running", "Ajout de 1 partie à la fin de la vidéo importée."
        db.commit()
    assert "Ajout de 1 partie à la fin de la vidéo importée" in client.get(f"/matches/{match_id}/analysis/result").text
    with SessionLocal() as db:  # assemblage fini, analyse en cours : plus d'annonce d'assemblage
        job = db.query(AnalysisJob).filter(AnalysisJob.match_id == match_id).order_by(AnalysisJob.id.desc()).first()
        job.message = "Lecture vidéo, score et reconnaissance des actions en cours."
        db.commit()
    assert 'id="partsAppending"' not in client.get(f"/matches/{match_id}/analysis/result").text


def test_failed_append_is_shown(monkeypatch):
    client, match_id = _match_with_video(monkeypatch)
    with SessionLocal() as db:
        db.get(Match, match_id).status = "analysis_failed"
        job = db.query(AnalysisJob).filter(AnalysisJob.match_id == match_id).order_by(AnalysisJob.id.desc()).first()
        job.status = "failed"
        job.message = "Ajout impossible : flux illisible. La vidéo déjà importée est conservée telle quelle."
        db.commit()
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="partsAppendFailed"' in html and 'id="partsAppending"' not in html
    assert "La vidéo déjà importée est conservée telle quelle." in html
