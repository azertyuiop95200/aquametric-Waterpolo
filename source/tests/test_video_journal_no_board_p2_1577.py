"""P2-1577 : journal à temps vidéo gardé (P1-1467), analyse de la vidéo TERMINÉE sans aucune lecture du tableau (vidéo
filmée des tribunes, sans incrustation) : la page disait encore « … tant que l'analyse de la vidéo n'a pas lu le tableau.
Revenez ici quand elle est terminée : un bouton datera chaque action » — bouton qui n'apparaîtra jamais.
Sonde du passage 595 : `sonde_un_fichier_pause.py --sans-bandeau --sans-chrono`."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import video_action_routes
from db import SessionLocal
from main import app
from models import AnalysisJob
from tests.tiny_video import tiny_mp4

JOURNAL = "video_s,equipe,joueur,type,issue\n20,Granville,4,tir,but\n100,Lille,7,tir,arret\n"


def _match(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1577-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}"},
                    files=[("video_file", ("m.mp4", tiny_mp4(63), "video/mp4")),
                           ("files", ("journal.csv", JOURNAL.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _job(mid, status):
    with SessionLocal() as db:
        for job in db.query(AnalysisJob).filter(AnalysisJob.match_id == mid, AnalysisJob.stage == "video_workflow"):
            db.delete(job)
        db.add(AnalysisJob(match_id=mid, stage="video_workflow", status=status, progress=100, message="x"))
        db.commit()


def test_analyse_terminee_sans_lecture_du_tableau(monkeypatch):
    client, mid = _match(monkeypatch)
    _job(mid, "complete")
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="videoJournalPending"' in page and "journal.csv" in page
    assert "l'analyse de la vidéo est terminée sans lire le tableau de score" in page.replace("&#x27;", "'")
    assert "ne peuvent pas être datées automatiquement" in page
    assert "Revenez ici quand elle est terminée" not in page
    assert "/codage/journal-video" not in page


def test_analyse_en_echec_ou_en_cours(monkeypatch):
    client, mid = _match(monkeypatch)
    _job(mid, "failed")
    page = client.get(f"/matches/{mid}/statistiques").text.replace("&#x27;", "'")
    assert "L'analyse de la vidéo s'est arrêtée sans lire le tableau : la relancer" in page
    assert "Revenez ici quand elle est terminée" not in page
    _job(mid, "running")  # en cours : texte d'attente inchangé
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "Revenez ici quand elle est terminée" in page
