"""P2-681 : vidéo(s) + fichier(s) de stats envoyés ensemble : l'import redirige vers /statistiques (lignes rejetées),
mais rien n'y disait que l'analyse vidéo tournait encore. Avis + lien vers la page du match pendant une analyse
réellement en cours ; aucun avis sinon."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _stats_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2681-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_no_notice_without_running_video_analysis():
    client, match_id = _stats_match()
    assert 'id="videoAnalysisRunning"' not in client.get(f"/matches/{match_id}/statistiques").text


def test_notice_while_video_analysis_runs_and_not_after():
    from db import SessionLocal
    from models import AnalysisJob
    client, match_id = _stats_match()
    with SessionLocal() as db:
        job = AnalysisJob(match_id=match_id, stage="video_workflow", status="running", progress=10, message="")
        db.add(job); db.commit(); job_id = job.id
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="videoAnalysisRunning"' in page and "Analyse vidéo en cours." in page
    assert f'<a href="/matches/{match_id}/analysis/result">Suivre l&#x27;analyse vidéo</a>' in page \
        or f'<a href="/matches/{match_id}/analysis/result">Suivre l\'analyse vidéo</a>' in page
    with SessionLocal() as db:
        db.get(AnalysisJob, job_id).status = "done"; db.commit()
    assert 'id="videoAnalysisRunning"' not in client.get(f"/matches/{match_id}/statistiques").text
