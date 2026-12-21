"""P2-303 : la page résultat montre l'état du suivi vidéo (étape 3) : terminé, en cours, en échec avec sa raison, ou
interrompu (tâche perdue) — avant, l'étape restait « Calibration automatique du bassin, puis suivi. » quoi qu'il arrive."""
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
    email = f"etat-suivi-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Etat", "email": email, "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_path, match.video_source = f"absent_{uuid.uuid4().hex[:6]}.mp4", "upload"
        owner = match.owner_id if hasattr(match, "owner_id") else None
        db.commit()
    return client, match_id, owner


def _set(match_id, owner, status, message="", progress=0, age=timedelta(0)):
    with SessionLocal() as db:
        row = db.query(MatchTracking).filter(MatchTracking.match_id == match_id).first()
        if row is None:
            row = MatchTracking(match_id=match_id, owner_id=owner)
            db.add(row)
        row.status, row.message, row.progress = status, message, progress
        row.updated_at = datetime.now(timezone.utc) - age
        db.commit()


def _step(client, match_id):
    html = client.get(f"/matches/{match_id}/analysis/result").text
    return html[html.index('id="stepTracking"') - 40:html.index('id="trackingLink"')]


def test_tracking_state_is_shown_on_the_result_page():
    client, match_id, owner = _match_with_video()
    step = _step(client, match_id)
    assert "Calibration automatique du bassin, puis suivi." in step and 'id="trackingState"' not in step

    _set(match_id, owner, "failed", "Suivi impossible : aucune partie de la vidéo n'a pu être calibrée")
    step = _step(client, match_id)
    assert "Dernier suivi en échec : Suivi impossible : aucune partie" in step and 'class="step todo"' in step

    _set(match_id, owner, "running", progress=45)
    assert "Suivi en cours (45 %)." in _step(client, match_id)

    _set(match_id, owner, "running", progress=45, age=timedelta(hours=4))
    assert "suivi interrompu" in _step(client, match_id)

    _set(match_id, owner, "done", "Suivi terminé")
    step = _step(client, match_id)
    assert "Suivi terminé : distances, cartes et 3D" in step and 'class="step done"' in step
