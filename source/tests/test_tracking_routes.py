"""Suivi vidéo dans le site (P0-10) : calibration automatique (aucun clic), suivi en tâche de fond, rapport enrichi."""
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
    assert client.post(f"/api/matches/{match_id}/suivi/calibration", json={"points": []}).status_code in (404, 405)
    assert client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 409
    assert f'href="/matches/{match_id}/suivi"' in client.get(f"/matches/{match_id}/analysis/result").text


def test_calibrate_track_and_report_end_to_end(tmp_path, monkeypatch):
    import services.tracking_setup as ts
    import tracking_routes as tr
    client = _client()
    match_id = _match(client, True, tmp_path)
    page = client.get(f"/matches/{match_id}/suivi")
    assert page.status_code == 200 and "calibration automatique" in page.text
    assert "Cliquer au moins" not in page.text and "/suivi/calibration" not in page.text
    frame = client.get(f"/matches/{match_id}/suivi/image?t=1")
    assert frame.status_code == 200 and frame.headers["content-type"] == "image/jpeg" and frame.content[:2] == b"\xff\xd8"
    # réglage invalide refusé tout de suite
    assert client.post(f"/matches/{match_id}/suivi/lancer", data={"pas_s": "3"}, follow_redirects=False).status_code == 400

    # échec de la calibration automatique : message clair, aucun repli vers des clics
    def fail(*a, **k):
        raise ValueError("Calibration automatique impossible : lignes du bassin introuvables.")
    monkeypatch.setattr(tr, "auto_points", fail)
    assert client.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 303
    failed = client.get(f"/api/matches/{match_id}/suivi").json()
    assert failed["status"] == "failed" and "automatique" in failed["message"] and "cliqu" not in failed["message"]

    # repères calculés automatiquement (ici : ceux de la vidéo synthétique)
    calls = []

    def auto(video, pool, start_s=0.0, end_s=None, duration_s=0.0):
        calls.append((start_s, end_s))
        return 0.0, sv.calibration()["points"], {"methode": "automatique (test)"}
    monkeypatch.setattr(tr, "auto_points", auto)
    assert ts.auto_points is not auto
    # Autre utilisateur : rien de visible ni de modifiable.
    other = _client()
    assert other.get(f"/matches/{match_id}/suivi").status_code == 404
    assert other.get(f"/matches/{match_id}/suivi/image?t=1").status_code == 404
    assert other.post(f"/matches/{match_id}/suivi/lancer", follow_redirects=False).status_code == 404
    started = client.post(f"/matches/{match_id}/suivi/lancer", data={"attaque_A": "droite", "pas_s": "0.5"},
                          follow_redirects=False)   # tâche exécutée par TestClient
    assert started.status_code == 303 and calls == [(0.0, None)]
    status = client.get(f"/api/matches/{match_id}/suivi").json()
    assert status["status"] == "done", status
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="spatial"' in report and "distance suivie" in report and "Suivi vidéo calibré inclus" in report
    assert "changement_de_cote" in report and "inconnu" in report     # mi-temps non renseignée : dit, pas deviné
    assert "Terminé" in client.get(f"/matches/{match_id}/suivi").text
    # P0-10 (g) : l'export complet joint le résumé du suivi (pistes anonymes, mesures à vérifier)
    import io
    import zipfile
    export = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert export.status_code == 200
    with zipfile.ZipFile(io.BytesIO(export.content)) as archive:
        names = archive.namelist()
        readme = next(n for n in names if n.endswith("/08_suivi_video/LISEZMOI_suivi.txt"))
        assert "À VÉRIFIER" in archive.read(readme).decode("utf-8")
        assert any(n.endswith("/08_suivi_video/pistes.csv") for n in names)
        assert any(n.endswith("/08_suivi_video/suivi_positions.json") for n in names)
        stats_readme = next(n for n in names if n.endswith("/07_statistiques/README.txt"))
        assert "08_suivi_video/" in archive.read(stats_readme).decode("utf-8")
