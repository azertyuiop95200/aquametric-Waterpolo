"""P2-345 : suppression d'un match pendant la fin d'une capture navigateur.

Avant : ``/browser-capture/finish`` publie le rapport puis met en file vérification, actions IA et enrichissement,
qui écrivent dans les lignes du match pendant plusieurs minutes ; « Supprimer » restait accepté pendant ce temps
(lignes orphelines ; en SQLite l'identifiant supprimé est réattribué au match suivant). Après : 409 motivé tant
qu'une tâche de fin de capture tourne, suppression acceptée ensuite ; une fin de capture qui arrive pendant la
suppression reçoit 404.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import capture_turbo_routes_v16 as v16
import video_action_routes
from db import SessionLocal
from main import app
from models import Match
from services import match_activity

FORM = {"source_start_second": "0", "source_duration_seconds": "2400", "playback_rate": "2", "parallel_segments": "4"}


def _captured_match():
    client = TestClient(app)
    email = f"p2345-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "F", "email": email, "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": "A", "opponent": f"B{uuid.uuid4().hex[:5]}",
                                                  "competition": "F", "match_date": "2026-09-09",
                                                  "video_url": "https://www.youtube.com/watch?v=Guo_UU282pI"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/", 1)[1].split("/", 1)[0])
    session_id = client.post(f"/matches/{match_id}/analysis/browser-capture/session", data=FORM).json()["session_id"]
    client.post(f"/matches/{match_id}/analysis/browser-capture/chunk", data={"session_id": session_id, "index": "0"},
                files={"chunk": ("c.webm", b"x" * 80 * 1024, "video/webm")})
    return client, match_id, session_id


def _delete(client, match_id):
    return client.post(f"/matches/{match_id}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)


def test_delete_refused_while_capture_background_tasks_run(monkeypatch):
    seen = []

    def verify(match_id, *args, **kwargs):
        # pendant la tâche de fond : le match ne peut pas être supprimé
        seen.append(("verify", _delete(client, match_id).status_code, match_activity.busy(match_id)))

    def actions(match_id, *args, **kwargs):
        seen.append(("actions", _delete(client, match_id).status_code, match_activity.busy(match_id)))

    monkeypatch.setattr(v16, "_verify_after_publish", verify)
    monkeypatch.setattr(v16.v14, "_enrich_after_report", lambda *a, **k: None)
    monkeypatch.setattr(video_action_routes, "run_capture_actions", actions)
    client, match_id, session_id = _captured_match()

    resp = client.post(f"/matches/{match_id}/analysis/browser-capture/finish",
                       data=dict(FORM, session_id=session_id, client_read_percent="100"))
    assert resp.status_code == 200
    assert [s[0] for s in seen] == ["verify", "actions"]
    assert all(code == 409 and busy for _name, code, busy in seen), seen
    with SessionLocal() as db:
        assert db.get(Match, match_id) is not None
    # toutes les tâches terminées : plus rien ne bloque
    assert not match_activity.busy(match_id)
    assert _delete(client, match_id).status_code == 303
    with SessionLocal() as db:
        assert db.get(Match, match_id) is None


def test_delete_refused_message_and_finish_during_deletion_is_404(monkeypatch):
    client, match_id, session_id = _captured_match()
    token = match_activity.hold(match_id)  # fin de capture en cours (autre requête)
    try:
        r = _delete(client, match_id)
        assert r.status_code == 409 and "capture" in r.text
    finally:
        match_activity.release(match_id, token)
    with match_activity.deleting(match_id) as free:
        assert free
        r = client.post(f"/matches/{match_id}/analysis/browser-capture/finish",
                        data=dict(FORM, session_id=session_id, client_read_percent="100"))
        assert r.status_code == 404
    assert not match_activity.busy(match_id)


def test_activity_registry_expires_lost_work_and_tracks_errors(monkeypatch):
    mid = 10_000_000 + int(uuid.uuid4().int % 1_000_000)
    token = match_activity.hold(mid)
    assert match_activity.busy(mid)
    real_time = match_activity.time.time
    monkeypatch.setattr(match_activity.time, "time", lambda: real_time() + match_activity.MAX_AGE_S + 1)
    assert not match_activity.busy(mid)      # tâche perdue : ne bloque pas indéfiniment
    monkeypatch.undo()
    match_activity.release(mid, token)

    def boom():
        raise RuntimeError("échec")
    task = match_activity.tracked(mid, boom)
    assert match_activity.busy(mid)          # compté dès la mise en file
    try:
        task()
    except RuntimeError:
        pass
    assert not match_activity.busy(mid)      # libéré même en cas d'erreur
