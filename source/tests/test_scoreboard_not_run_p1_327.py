"""P1-327 : dossier sans aucune analyse automatique enregistrée (lien seul jamais capturé, vidéo importée pas encore
analysée). Page résultat et rapport exporté annonçaient « Analyse sans mesures sportives … 0 lecture du score … La fin
du traitement ne signifie pas que toutes les actions ont été reconnues » alors qu'aucun traitement n'avait eu lieu.
Ils disent maintenant « Analyse automatique pas encore faite » (ou « en cours » si une tâche tourne) ; une analyse
réellement terminée sans lecture garde son diagnostic."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from services.analysis_diagnostics import analysis_diagnostics

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _render(automatic, job="not_run", video_path=""):
    from types import SimpleNamespace
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
    return env.get_template("analysis_scoreboard_evidence.html").render(
        match=SimpleNamespace(video_path=video_path),
        snapshot={"diagnostics": analysis_diagnostics(automatic, []), "automatic": automatic,
                  "vision": {"available": False}, "verified_events": [], "job": {"status": job}})


def test_never_analysed_link_says_not_done_yet():
    html = _render({"available": False, "observations": [], "candidates": []})
    assert "Analyse automatique pas encore faite" in html and "Un lien seul ne fournit aucune image" in html
    assert "Analyse sans mesures sportives" not in html and "La fin du traitement" not in html


def test_uploaded_video_waiting_or_running():
    idle = _render({"available": False}, video_path="/up/m.mp4")
    assert "Analyse automatique pas encore faite" in idle and "Un lien seul" not in idle
    running = _render({"available": False}, job="running", video_path="/up/m.mp4")
    assert "Analyse automatique en cours" in running and "La fin du traitement" not in running


def test_finished_analysis_without_readings_keeps_its_diagnostic():
    html = _render({"available": True, "observations": [], "candidates": [], "summary": {}})
    assert "Analyse sans mesures sportives" in html and "pas encore faite" not in html


def test_link_only_export_says_not_done_yet():
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1327-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    created = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": "Test",
                                                        "video_url": "https://youtu.be/Guo_UU282pI"},
                          follow_redirects=False)
    assert created.status_code == 303
    mid = int(created.headers["location"].split("/matches/")[1].split("/")[0])
    text = client.get(f"/matches/{mid}/analysis/report.html").text
    assert 'id="analysisNotRun"' in text and "Analyse sans mesures sportives" not in text
