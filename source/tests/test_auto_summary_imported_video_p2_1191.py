"""P2-1191 : page d'analyse d'un match avec VIDÉO IMPORTÉE sans donnée automatique : le résumé « Analyse vidéo
automatique » disait « pas encore de données (importe ou capture la vidéo) » alors que la vidéo est importée.
En cours : « analyse de la vidéo importée en cours » ; sinon : « lancer ou relancer l'analyse ». Sans vidéo : inchangé."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21191-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _set(match_id, **values):
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        for k, v in values.items():
            setattr(m, k, v)
        db.commit()


def _summary(client, match_id):
    text = client.get(f"/matches/{match_id}/analysis/result").text
    i = text.index("<b>Analyse vidéo automatique</b>")
    return text[i:text.index("</summary>", i)]


def test_imported_video_summary_does_not_ask_to_import():
    client, match_id = _client_and_match()
    _set(match_id, video_path="uploads/1/match.mp4", status="analysis_ready")
    s = _summary(client, match_id)
    assert "videoAnalysisNotDoneHint" in s and "importe ou capture" not in s
    _set(match_id, status="analysis_running")
    s = _summary(client, match_id)
    assert "videoAnalysisRunningHint" in s and "importe ou capture" not in s


def test_without_video_summary_unchanged():
    client, match_id = _client_and_match()
    assert "importe ou capture la vidéo" in _summary(client, match_id)
