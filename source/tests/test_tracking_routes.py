"""Suivi vidéo dans le site (P0-10) : calibration cliquée, suivi en tâche de fond, rapport statistique enrichi."""
import os
import shutil
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("cv2")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import Match
from tests import synthetic_pool_video as sv


def _client():
    client = TestClient(app)
    email = f"suivi-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "Suivi", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    return client


def _match(client, with_video, tmp_path):
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    if with_video:
        from analysis_product_routes import UPLOAD_DIR
        src = tmp_path / "bassin.avi"
        sv.render(src, duration_s=12.0, fps=10)
        name = f"suivi_{uuid.uuid4().hex[:8]}.avi"
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, UPLOAD_DIR / name)
        with SessionLocal() as db:
            match = db.get(Match, match_id)
            match.video_path, match.video_source = name, "upload"
            db.commit()
    return match_id


def test_youtube_only_match_explains_that_a_file_is_needed(tmp_path):
    client = _client()
    match_id = _match(client, False, tmp_path)
    page = client.get(f"/matches/{match_id}/suivi")
    assert page.status_code == 200 and 'id="noVideo"' in page.text and "lien YouTube seul" in page.text
    assert client.post(f"/api/matches/{match_id}/suivi/calibration", json={"points": []}).status_code == 409
    assert client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 409
    assert f'href="/matches/{match_id}/suivi"' in client.get(f"/matches/{match_id}/analysis/result").text


def test_calibrate_track_and_report_end_to_end(tmp_path):
    client = _client()
    match_id = _match(client, True, tmp_path)
    page = client.get(f"/matches/{match_id}/suivi")
    assert page.status_code == 200 and "Ligne de but gauche × bord côté caméra" in page.text
    frame = client.get(f"/matches/{match_id}/suivi/image?t=1")
    assert frame.status_code == 200 and frame.headers["content-type"] == "image/jpeg" and frame.content[:2] == b"\xff\xd8"
    assert client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 409  # pas calibré
    bad = client.post(f"/api/matches/{match_id}/suivi/calibration", json={"points": sv.calibration()["points"][:3]})
    assert bad.status_code == 400 and "au moins 4" in bad.json()["detail"]
    ok = client.post(f"/api/matches/{match_id}/suivi/calibration",
                     json={"image_cle_s": 0, "points": sv.calibration()["points"], "attaque_A": "droite", "pas_s": 0.5})
    assert ok.status_code == 200 and ok.json()["erreur_mesurable"] is False
    # Autre utilisateur : rien de visible ni de modifiable.
    other = _client()
    assert other.get(f"/matches/{match_id}/suivi").status_code == 404
    assert other.get(f"/matches/{match_id}/suivi/image?t=1").status_code == 404
    assert other.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 404
    started = client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False)   # tâche exécutée par TestClient
    assert started.status_code == 303
    status = client.get(f"/api/matches/{match_id}/suivi").json()
    assert status["status"] == "done", status
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="spatial"' in report and "distance suivie" in report and "Suivi vidéo calibré inclus" in report
    assert "changement_de_cote" in report and "inconnu" in report     # mi-temps non renseignée : dit, pas deviné
    assert "Terminé" in client.get(f"/matches/{match_id}/suivi").text
