"""P2-2510 / P2-2511 / P2-2512 (sonde 691) : vidéo importée seule, analysée (lecture du tableau, buts candidats) : le sommaire 00_README.txt
du dossier ZIP ne disait rien de la couverture (début de Q1 non filmé, vidéo arrêtée en Q2, score final non lu) ni du score
relu au tableau ; les KPI vides de 02_kpis se lisaient comme un match sans action. Même texte que le rapport."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import services.analysis_product as product
from main import app
from tests.tiny_video import tiny_mp4

MESSAGE = ("Résultats partiels : la couverture exhaustive du match n’est pas établie. Vidéo arrêtée avant la fin du match "
           "(dernière lecture du tableau : Q2 6:30, à 209,8 s de la vidéo) : fin de Q2 et Q3, Q4 non filmées ; aucune "
           "action de ces moments n’est vue, le score final n’est pas lu.")


def _match(client):
    client.post("/register", data={"name": "Z", "email": f"z-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files={"video_file": ("match.mp4", tiny_mp4(41), "video/mp4")}, follow_redirects=False)
    return int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])


def _readme(client, match_id):
    r = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert r.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(r.content))
    name = next(n for n in archive.namelist() if n.endswith("/00_README.txt"))
    return archive.read(name).decode("utf-8")


def _patch(monkeypatch, diagnostics=None, candidates=None, job=None):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    real = product.analysis_snapshot

    def fake(db, match):
        snap = real(db, match)
        if candidates is not None:
            snap["automatic"] = dict(snap["automatic"], candidates=candidates)
        if diagnostics is not None:
            snap["diagnostics"] = diagnostics
        if job is not None:
            snap["job"] = job
            snap["vision"] = dict(snap["vision"], available=False)
        return snap
    monkeypatch.setattr(product, "analysis_snapshot", fake)


def test_readme_says_video_coverage_and_last_score(monkeypatch):
    _patch(monkeypatch, diagnostics={
        "outcome": "partial", "message": MESSAGE, "observations": 25, "score_readings": 25, "goal_candidates": 3,
        "score_change_windows": 0, "verified_events": 0,
        "latest_repeated_score": {"left": 2, "right": 1, "second": 209.75},
        "scoreboard_sides": {"left": "Granville", "right": "Lille", "readings": 25, "example": "GRANVILLE 2 - 1 LILLE"}},
        candidates=[{"id": 1, "second": 30, "event_type": "goal_candidate_home", "confidence": .7, "summary": "s",
                     "source": "ocr"}])
    client = TestClient(app)
    readme = _readme(client, _match(client))
    assert "ANALYSE VIDÉO AUTOMATIQUE — RÉSULTATS PARTIELS" in readme
    assert "fin de Q2 et Q3, Q4 non filmées" in readme and "le score final n’est pas lu" in readme
    assert "25 lectures du score · 3 changements de score candidats à vérifier" in readme
    assert "0 événement confirmé" in readme
    assert ("Dernier score relu au tableau : 2–1 à 209,8 s de la vidéo (gauche du bandeau : Granville, droite : Lille"
            in readme)
    assert "pas nécessairement le score final" in readme
    assert "vides = non mesurés, pas zéro" in readme


def test_readme_sides_unknown_and_confirmed_events(monkeypatch):
    _patch(monkeypatch, diagnostics={
        "outcome": "partial", "message": "Résultats partiels.", "observations": 4, "goal_candidates": 1,
        "score_change_windows": 1, "verified_events": 2, "latest_repeated_score": {"left": 1, "right": 0, "second": 12}},
        candidates=[{"id": 1, "second": 5, "event_type": "goal_candidate_home", "confidence": .7, "summary": "s",
                     "source": "ocr"}])
    client = TestClient(app)
    readme = _readme(client, _match(client))
    assert "4 lectures du score · 2 changements de score candidats" in readme
    assert "2 événements confirmés" in readme
    assert "équipes à confirmer" in readme
    assert "pas zéro" not in readme.split("ANALYSE VIDÉO", 1)[1]


def test_not_run_analysis_said(monkeypatch):
    """P2-2511 : fichier importé, aucune analyse enregistrée : les fichiers vidéo vides ne sont pas « aucune action »."""
    _patch(monkeypatch, job={"status": "not_run", "stage": "", "progress": 0, "message": ""})
    client = TestClient(app)
    readme = _readme(client, _match(client))
    assert "ANALYSE VIDÉO AUTOMATIQUE PAS ENCORE FAITE" in readme
    assert "non mesuré, pas « aucune action »" in readme
    assert "RÉSULTATS PARTIELS" not in readme


def test_failed_analysis_said_with_its_message(monkeypatch):
    _patch(monkeypatch, job={"status": "failed", "stage": "x", "progress": 10, "message": "Fichier vidéo illisible."})
    client = TestClient(app)
    readme = _readme(client, _match(client))
    assert "ANALYSE VIDÉO AUTOMATIQUE EN ÉCHEC : Fichier vidéo illisible. —" in readme


def test_running_analysis_said(monkeypatch):
    _patch(monkeypatch, job={"status": "running", "stage": "x", "progress": 40, "message": ""})
    client = TestClient(app)
    readme = _readme(client, _match(client))
    assert "EN COURS au moment de l'export" in readme


def test_helper_silent_without_readings():
    assert product._video_analysis_readme({"diagnostics": {}, "automatic": {}}, True) == ""
    assert product._video_analysis_readme({"diagnostics": {"message": "x", "observations": 3}, "automatic": {}}, False) == ""

    class NoVideo:
        video_path = ""
        video_url = ""
    assert product._video_analysis_readme({"diagnostics": {}, "automatic": {}, "job": {"status": "not_run"}}, False,
                                          NoVideo()) == ""


def test_link_never_captured_said(monkeypatch):
    """P2-2512 : lien YouTube jamais capturé : les fichiers vidéo vides ne sont pas « aucune action »."""
    import services.complete_analysis_runner as complete
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    client = TestClient(app)
    client.post("/register", data={"name": "Z", "email": f"z-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": "https://www.youtube.com/watch?v=abcdefghijk"}, follow_redirects=False)
    readme = _readme(client, int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1]))
    assert "LIEN VIDÉO NON ANALYSÉ" in readme
    assert "non mesuré, pas « aucune action »" in readme
    assert "ANALYSE VIDÉO AUTOMATIQUE" not in readme


def test_analysis_without_any_reading_said():
    """P3-2513 : vidéo analysée sans bandeau lisible : « sans mesures sportives » et son message."""
    text = product._video_analysis_readme({"diagnostics": {
        "outcome": "no_measurements", "message": "Aucun tableau de score lisible dans la vidéo.", "observations": 0},
        "automatic": {}}, True)
    assert "ANALYSE VIDÉO SANS MESURES SPORTIVES" in text
    assert "Aucun tableau de score lisible dans la vidéo." in text
    assert "0 lecture du score · 0 changement de score candidat à vérifier" in text
    assert "vides = non mesurés, pas zéro" in text
