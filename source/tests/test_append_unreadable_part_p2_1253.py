"""P2-1253 : « Ajouter des parties » acceptait une partie illisible (export incomplet, faux .mp4) ; l'échec n'apparaissait
qu'après l'assemblage en arrière-plan (« Ajout impossible », sans nommer le fichier). Désormais refus immédiat : fichier
nommé, copies effacées, aucun assemblage ni job, vidéo existante intacte."""
import os
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import AnalysisJob, Match
from tests.tiny_video import tiny_mp4


def _match_with_readable_video(monkeypatch, calls):
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **kw: None)
    monkeypatch.setattr(video_action_routes, "append_parts_background", lambda *a, **kw: calls.append(a))
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p21253-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("Q1.mp4", tiny_mp4(11), "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        db.get(Match, match_id).status = "analysis_complete"
        for job in db.query(AnalysisJob).filter(AnalysisJob.match_id == match_id):
            job.status = "complete"
        db.commit()
    return client, match_id


def test_unreadable_part_is_refused_at_once_and_named(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client, match_id = _match_with_readable_video(monkeypatch, calls)
    with SessionLocal() as db:
        before_path = db.get(Match, match_id).video_path
        jobs_before = len(db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id)).all())
    files_before = set(os.listdir(UPLOAD_DIR))
    r = client.post(f"/matches/{match_id}/video/append", data={"position": "fin"},
                    files=[("video_file", ("Q2.mp4", tiny_mp4(12), "video/mp4")),
                           ("video_file", ("Q3.mp4", b"\x00\x00\x00\x18ftypmp42" + os.urandom(2048), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "« Q3.mp4 »" in r.text and "« Q2.mp4 »" not in r.text and "Rien n’a été ajouté" in r.text
    assert calls == []                                          # aucun assemblage
    assert set(os.listdir(UPLOAD_DIR)) - files_before == set()  # copies effacées
    with SessionLocal() as db:
        assert db.get(Match, match_id).video_path == before_path
        assert len(db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id)).all()) == jobs_before
    assert (UPLOAD_DIR / before_path).read_bytes() == tiny_mp4(11)


def test_readable_parts_are_still_appended(monkeypatch):
    calls = []
    client, match_id = _match_with_readable_video(monkeypatch, calls)
    r = client.post(f"/matches/{match_id}/video/append", data={"position": "fin"},
                    files={"video_file": ("Q2.mp4", tiny_mp4(12), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert len(calls) == 1 and calls[0][3] == ["Q2.mp4"]
