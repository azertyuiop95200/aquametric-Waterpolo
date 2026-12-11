"""P2-304 : le rapport statistique (/statistiques) dit qu'un suivi vidéo est en cours, en échec ou interrompu — avant,
les sections de suivi manquaient sans explication (seulement « Suivi vidéo calibré » requis dans la couverture)."""
import os
import uuid
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from match_stats_models import MatchTracking
from models import Match


def _match_with_video():
    client = TestClient(app)
    email = f"stats-suivi-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Etat", "email": email, "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_path, match.video_source = f"absent_{uuid.uuid4().hex[:6]}.mp4", "upload"
        owner = match.owner_id
        db.commit()
    return client, match_id, owner


def _set(match_id, owner, status, message="", progress=0, age=timedelta(0), result_path=""):
    with SessionLocal() as db:
        row = db.query(MatchTracking).filter(MatchTracking.match_id == match_id).first()
        if row is None:
            row = MatchTracking(match_id=match_id, owner_id=owner)
            db.add(row)
        row.status, row.message, row.progress, row.result_path = status, message, progress, result_path
        row.updated_at = datetime.now(timezone.utc) - age
        db.commit()


def test_stats_report_states_why_tracking_sections_are_missing():
    client, match_id, owner = _match_with_video()
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "Suivi vidéo en" not in html and "Suivi vidéo terminé mais" not in html

    _set(match_id, owner, "failed", "Suivi impossible : aucune partie de la vidéo n'a pu être calibrée.")
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "Suivi vidéo en échec : Suivi impossible : aucune partie de la vidéo n" in html
    assert "calibrée. Distances, cartes et 3D absentes" in html  # point final du message non doublé

    _set(match_id, owner, "running", progress=30)
    assert "Suivi vidéo en cours (30 %)" in client.get(f"/matches/{match_id}/statistiques").text

    _set(match_id, owner, "running", progress=30, age=timedelta(hours=4))
    assert "suivi interrompu" in client.get(f"/matches/{match_id}/statistiques").text

    _set(match_id, owner, "done", "Suivi terminé", result_path=f"/nonexistent/{uuid.uuid4().hex}.json")
    assert "Suivi vidéo terminé mais résultat illisible" in client.get(f"/matches/{match_id}/statistiques").text
