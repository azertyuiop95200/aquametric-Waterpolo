"""P1-344 : vidéo importée dont aucune image ne se décode (fichier corrompu / autre format renommé en .mp4).
L'analyse de fond échouait avec « Le traitement s’est interrompu… relance l’analyse » (inutile) et la page résultat
affichait « Analyse automatique pas encore faite … aucun traitement vidéo n’a encore eu lieu », bloc replié sous
« pas encore de données (importe ou capture la vidéo) » alors que la vidéo était importée."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from video_action_routes import _failure_message


def test_failure_message_for_undecodable_video():
    msg = _failure_message(RuntimeError("Video metadata is present but frames cannot be decoded/searched reliably."))
    assert "Fichier vidéo illisible" in msg and "MP4 (H.264)" in msg
    assert "relance" in _failure_message(ValueError("autre chose"))


def test_result_page_reports_failed_analysis_of_garbage_upload(monkeypatch):
    import services.video_readable as _vr  # P2-1255 : fichier qui passe le contrôle d’import mais échoue ensuite
    monkeypatch.setattr(_vr, "refused_at_import", lambda path: False)
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1344-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"},
                    files=[("video_file", ("match.mp4", b"pas une video" * 200, "video/mp4"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = re.search(r"/matches/(\d+)", r.headers["location"]).group(1)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="analysisFailed"' in html and "Fichier vidéo illisible" in html
    assert "aucun traitement vidéo n’a encore eu lieu" not in html
    assert 'id="videoAnalysisFailedHint"' in html
    assert re.search(r'<details class="tech-details" id="videoAnalysisDetails" open>', html)


def test_failed_assembly_names_the_unreadable_part(tmp_path, monkeypatch):
    """P1-345 : 2 fichiers dont un illisible — la page disait « (voir le message de l’analyse) » sans jamais l'afficher,
    puis « Aucune vidéo pour ce match » ; la raison (quel fichier) est maintenant écrite à l'étape 1."""
    import services.video_readable as _vr  # P2-1255 : fichier qui passe le contrôle d’import mais échoue ensuite
    monkeypatch.setattr(_vr, "refused_at_import", lambda path: False)
    import subprocess
    from fastapi.testclient import TestClient
    from main import app
    ok = tmp_path / "ok.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "3",
                    "-pix_fmt", "yuv420p", str(ok)], check=True)
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1345-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"},
                    files=[("video_file", ("q1.mp4", ok.read_bytes(), "video/mp4")),
                           ("video_file", ("q2.mp4", b"junk" * 500, "video/mp4"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = re.search(r"/matches/(\d+)", r.headers["location"]).group(1)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    step = html[html.index('id="partsAssemblyFailed"'):]
    step = step[:step.index("</span>")]
    assert "q2.mp4" in step and "illisible" in step and "voir le message" not in step
    # P3-104 : pas de ponctuation doublée (« décodable. : importe-les ») entre le message et la consigne.
    assert ". :" not in step and ". Importe-les de nouveau ci-dessous." in step
    assert "Aucune vidéo pour ce match" not in html and "Fichiers vidéo non assemblés" in html
