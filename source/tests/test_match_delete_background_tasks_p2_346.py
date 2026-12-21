"""P2-346 (suite de P2-345) : les autres tâches de fond qui écrivent dans un match bloquent aussi sa suppression.

Actions vidéo IA lancées à la main (``/analysis/actions/start``), découpe des extraits pour l'export
(``_start_media_job``) : avant, « Supprimer » était accepté pendant qu'elles écrivaient dans le match.
"""
import os
import threading
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

import analysis_product_routes as apr
import video_action_routes
from db import SessionLocal
from main import app
from models import Club, Match, Team, User
from services import match_activity


def _owner_and_match(video_path=""):
    client = TestClient(app)
    email = f"p2346-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        uid = db.scalar(select(User).where(User.email == email)).id
        club = Club(name=f"Club {uuid.uuid4().hex[:6]}", owner_id=uid)
        db.add(club); db.flush()
        team = Team(name="Équipe", club_id=club.id, owner_id=uid)
        db.add(team); db.flush()
        match = Match(owner_id=uid, team_id=team.id, opponent="Adv", video_source="upload" if video_path else "none",
                      video_path=video_path, status="analysis_ready")
        db.add(match); db.commit()
        return client, match.id


def _delete(client, mid):
    return client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)


def test_manual_video_actions_block_deletion(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"p2346_{uuid.uuid4().hex[:8]}.mp4"
    (UPLOAD_DIR / name).write_bytes(b"video")
    client, mid = _owner_and_match(name)
    seen = []
    monkeypatch.setattr(video_action_routes, "provider_configuration", lambda: {"configured": True, "message": ""})
    monkeypatch.setattr(video_action_routes, "run_progress", lambda db, match: {"active": False})
    monkeypatch.setattr(video_action_routes, "run_upload_actions",
                        lambda match_id: seen.append(_delete(client, match_id).status_code))
    r = client.post(f"/matches/{mid}/analysis/actions/start", follow_redirects=False)
    assert r.status_code == 303
    assert seen == [409]
    assert not match_activity.busy(mid)
    assert _delete(client, mid).status_code == 303


def test_export_media_job_blocks_deletion():
    client, mid = _owner_and_match()
    started, release = threading.Event(), threading.Event()
    codes = []

    def work(session, match):
        started.set()
        release.wait(10)

    assert apr._start_media_job(mid, work) is True
    assert started.wait(10)
    codes.append(_delete(client, mid).status_code)
    release.set()
    for _ in range(200):
        if not match_activity.busy(mid) and mid not in apr._EXPORT_MEDIA_RUNNING:
            break
        threading.Event().wait(0.05)
    assert codes == [409]
    assert _delete(client, mid).status_code == 303


def test_export_media_job_not_started_while_match_is_being_deleted():
    _client, mid = _owner_and_match()
    with match_activity.deleting(mid) as free:
        assert free
        assert apr._start_media_job(mid, lambda session, match: None) is False
    assert mid not in apr._EXPORT_MEDIA_RUNNING
