"""P2-2570 : vidéo importée SEULE — la page résultat disait seulement « Fichier vidéo importé. » et le dossier ZIP
(00_README.txt, 06_sources/source.txt) ne nommait jamais le fichier, alors que son nom d'origine est gardé depuis
P1-2562. Une vidéo importée avant P1-2562 (nom technique d'enregistrement) n'affiche jamais ce nom technique."""
import io
import uuid
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import AnalysisJob, Match
from tests.tiny_video import tiny_mp4


def _match_with_video(monkeypatch, filename):
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **kw: None)
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p22570-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/video/attach",
                    files={"video_file": (filename, tiny_mp4(31), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        db.get(Match, match_id).status = "analysis_complete"
        for job in db.query(AnalysisJob).filter(AnalysisJob.match_id == match_id):
            job.status, job.message = "complete", "Traitement terminé."
        db.commit()
    return client, match_id


def _zip_texts(client, match_id):
    r = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
        names = archive.namelist()
        readme = archive.read(next(n for n in names if n.endswith("00_README.txt"))).decode("utf-8")
        source = archive.read(next(n for n in names if n.endswith("06_sources/source.txt"))).decode("utf-8")
        report = archive.read(next(n for n in names if n.endswith("01_report/report.html"))).decode("utf-8")
    return readme, source, report


def test_single_video_named_on_result_page_and_zip(monkeypatch):
    client, match_id = _match_with_video(monkeypatch, "Granville Q3.mp4")
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'Fichier vidéo importé : <span id="videoFileName">« Granville Q3.mp4 »</span>.' in html
    readme, source, report = _zip_texts(client, match_id)
    assert "VIDÉO IMPORTÉE : un seul fichier, « Granville Q3.mp4 »" in readme
    # P2-2572 : rapport portable (01_report/report.html du ZIP et « Télécharger le rapport (HTML) »)
    assert 'id="videoFileName">Vidéo importée : un seul fichier, « Granville Q3.mp4 »' in report
    download = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert "« Granville Q3.mp4 »" in download
    assert "video_file=Granville Q3.mp4\n" in source


def test_technical_name_never_shown(monkeypatch):
    client, match_id = _match_with_video(monkeypatch, "Q1.mp4")
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import original_name_path
    with SessionLocal() as db:
        stored = UPLOAD_DIR / Path(db.get(Match, match_id).video_path).name
    original_name_path(stored).unlink()  # vidéo importée avant P1-2562 : nom d'origine inconnu
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="videoFileName"' not in html and "Fichier vidéo importé." in html
    assert stored.name not in html
    readme, source, report = _zip_texts(client, match_id)
    assert "VIDÉO IMPORTÉE : un seul fichier" not in readme and "video_file=" not in source
    assert 'id="videoFileName"' not in report and stored.name not in report
