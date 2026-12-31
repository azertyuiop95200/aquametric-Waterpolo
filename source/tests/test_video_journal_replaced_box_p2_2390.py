"""P2-2390 : journal à temps vidéo gardé (P1-1467) dont la feuille par joueuse a été REMPLACÉE ensuite par une feuille
importée (« Ajouter » d'une feuille par joueuse) : les pages Statistiques et Résultat disaient encore « Ses actions
restent comptées sans date » alors que seule la feuille importée est comptée (l'import l'avait dit lui-même : « Feuille
par joueuse tirée du journal … remplacée par la feuille importée »).
Sonde du passage 679 : `sonde_un_fichier_pause.py --duree 8 --sans-bandeau --sans-chrono --dater --xlsx classeur
--feuilles q12 --tableaux mt-ecart`."""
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
SHEET = "Equipe;Bonnet;Buts;Tirs\nGranville;4;2;3\nGranville;7;1;2\nLille;9;1;1\n"


def _match(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p2390-{uuid.uuid4().hex[:10]}@example.com",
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


def _page(client, mid):
    return client.get(f"/matches/{mid}/statistiques").text.replace("&#x27;", "'")


def test_journal_seul_reste_compte_sans_date(monkeypatch):
    client, mid = _match(monkeypatch)
    _job(mid, "complete")
    page = _page(client, mid)
    assert "Ses actions restent comptées sans date" in page
    assert "ne sont plus comptées" not in page


def test_feuille_importee_remplace_celle_du_journal(monkeypatch):
    client, mid = _match(monkeypatch)
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("feuille.csv", SHEET.encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    assert "remplacée par la feuille importée" in r.text
    for status, extra in (("complete", "ne peuvent pas être datées automatiquement"),
                          ("failed", "la relancer"),
                          ("running", "Revenez ici quand elle est terminée")):
        _job(mid, status)
        page = _page(client, mid)
        assert 'id="videoJournalPending"' in page, status
        assert "ne sont plus comptées" in page and "feuille importée ensuite, seule comptée" in page, status
        assert "comptées sans date" not in page, status
        assert extra in page, status
