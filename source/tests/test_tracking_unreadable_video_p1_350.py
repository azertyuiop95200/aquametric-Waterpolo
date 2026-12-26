"""P1-350 : page de suivi d'un match dont le fichier vidéo importé est illisible.

Avant : `/matches/{id}/suivi` répondait 500 (gabarit lisant `info.duration_s` sur un dict vide) et
`/suivi/lancer` mettait un suivi en file sur une vidéo dont aucune image n'est lisible.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def _client():
    client = TestClient(app)
    email = f"suivi-illisible-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Suivi", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    return client


def _match_with_corrupt_video(monkeypatch, client) -> int:
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    import services.video_readable as _vr  # P2-1255 : fichier qui passe le contrôle d’import mais échoue ensuite
    monkeypatch.setattr(_vr, "refused_at_import", lambda path: False)
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files={"video_file": ("match.mp4", b"pas une video " * 300, "video/mp4")},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])


def test_tracking_page_explains_unreadable_video_instead_of_500(monkeypatch):
    client = _client()
    match_id = _match_with_corrupt_video(monkeypatch, client)
    r = client.get(f"/matches/{match_id}/suivi")
    assert r.status_code == 200
    assert 'id="unreadableVideo"' in r.text and "Fichier vidéo illisible" in r.text
    # Ni aperçu, ni formulaire de lancement sur une vidéo sans image lisible.
    assert 'id="frame"' not in r.text
    assert f'action="/matches/{match_id}/suivi/lancer"' not in r.text


def test_tracking_start_refuses_unreadable_video(monkeypatch):
    client = _client()
    match_id = _match_with_corrupt_video(monkeypatch, client)
    r = client.post(f"/matches/{match_id}/suivi/lancer", data={"attaque_A": "droite"}, follow_redirects=False)
    assert r.status_code == 409
    assert "illisible" in r.json()["detail"]
    status = client.get(f"/api/matches/{match_id}/suivi").json()
    assert status["status"] == "none"
