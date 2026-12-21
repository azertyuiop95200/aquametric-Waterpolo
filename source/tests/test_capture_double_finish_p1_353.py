"""P1-353 : deux « Terminer la capture » simultanés pour la même session.

Avant : chaque envoi publiait son rapport (2 VisionAnalysis + 2 AutonomousAnalysis pour une seule capture) et mettait
en file deux fois la vérification, les actions IA et l'enrichissement ; un envoi pouvait même échouer (FileNotFoundError
sur le ``progress.tmp`` commun). Requêtes réellement simultanées : plusieurs ``TestClient`` partageant le cookie.
"""
import os
import threading
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import func, select

import capture_turbo_routes
import capture_turbo_routes_v16 as v16
import video_action_routes
from db import SessionLocal
from main import app
from models import AutonomousAnalysis, VisionAnalysis

FORM = {"source_start_second": "0", "source_duration_seconds": "2400", "playback_rate": "2", "parallel_segments": "4"}


def test_simultaneous_finishes_publish_one_report(monkeypatch):
    calls, guard = {"verify": 0, "enrich": 0, "actions": 0}, threading.Lock()

    def count(key):
        def _f(*a, **kw):
            with guard:
                calls[key] += 1
        return _f
    monkeypatch.setattr(v16, "_verify_after_publish", count("verify"))
    monkeypatch.setattr(v16.v14, "_enrich_after_report", count("enrich"))
    monkeypatch.setattr(video_action_routes, "run_capture_actions", count("actions"))

    first = TestClient(app)
    email = f"fin-double-{uuid.uuid4().hex[:10]}@example.com"
    first.post("/register", data={"name": "F", "email": email, "password": "password123"})
    r = first.post("/analysis/url/create", data={"team_name": "A", "opponent": f"B{uuid.uuid4().hex[:5]}",
                                                 "competition": "F", "match_date": "2026-09-09",
                                                 "video_url": "https://www.youtube.com/watch?v=Guo_UU282pI"},
                   follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/", 1)[1].split("/", 1)[0])
    session_id = first.post(f"/matches/{match_id}/analysis/browser-capture/session", data=FORM).json()["session_id"]
    first.post(f"/matches/{match_id}/analysis/browser-capture/chunk", data={"session_id": session_id, "index": "0"},
               files={"chunk": ("c.webm", b"x" * 80 * 1024, "video/webm")})
    clients = [first]
    for _ in range(2):
        other = TestClient(app)
        other.cookies.update(first.cookies)
        clients.append(other)
    results = []

    def finish(client):
        resp = client.post(f"/matches/{match_id}/analysis/browser-capture/finish",
                           data=dict(FORM, session_id=session_id, client_read_percent="100"))
        results.append((resp.status_code, resp.json().get("report_ready")))
    threads = [threading.Thread(target=finish, args=(c,)) for c in clients]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert results == [(200, True)] * 3          # chaque envoi reçoit le même rapport, aucun échec
    assert calls == {"verify": 1, "enrich": 1, "actions": 1}
    db = SessionLocal()
    try:
        for model in (VisionAnalysis, AutonomousAnalysis):
            assert db.scalar(select(func.count()).select_from(model).where(model.match_id == match_id)) == 1
    finally:
        db.close()


def test_base_state_writer_survives_concurrent_writers(tmp_path):
    errors = []
    # v16 a résolu `_write_state` à son import : il doit être sûr quel que soit l’ordre des imports.
    writer = v16._write_state

    def write(i):
        try:
            for j in range(40):
                writer(tmp_path, {"writer": i, "n": j})
        except Exception as exc:   # pragma: no cover - échec attendu sans le correctif
            errors.append(exc)
    threads = [threading.Thread(target=write, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert capture_turbo_routes._read_state(tmp_path)["n"] == 39
    assert not list(tmp_path.glob("*.tmp"))
