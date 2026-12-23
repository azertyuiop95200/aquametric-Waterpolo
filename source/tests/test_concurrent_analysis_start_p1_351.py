"""P1-351 : clics rapprochés sur « Lancer l'analyse » / double envoi d'un import → une seule analyse par match.

Avant : vérifié sur un vrai serveur (uvicorn, 3 requêtes simultanées) : deux analyses complètes tournaient EN MÊME
TEMPS sur le même match (même dossier de preuves, mêmes statistiques réécrites), car la vérification « analyse en
cours ? » et la création du job n'étaient pas faites d'un seul tenant, et la tâche de fond ne vérifiait rien.
"""
import os
import threading
import time
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import AnalysisJob
from tests.tiny_video import tiny_mp4


def _client():
    client = TestClient(app)
    email = f"double-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Double", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    return client


def _video_match(monkeypatch, client) -> int:
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files={"video_file": ("match.mp4", os.urandom(2048), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])


def test_start_guard_is_atomic_between_two_requests(monkeypatch):
    """Deux demandes simultanées : la 2ᵉ attend la fin de la 1ʳᵉ (job enregistré) puis est refusée (409)."""
    import video_action_routes as routes
    match_id = _video_match(monkeypatch, _client())
    real_active = routes.workflow_active

    def slow_active(db, mid):
        found = real_active(db, mid)
        time.sleep(0.2)          # élargit la fenêtre où, sans verrou, l'autre demande passait aussi
        return found
    monkeypatch.setattr(routes, "workflow_active", slow_active)
    outcomes = []

    def start():
        with SessionLocal() as db:
            try:
                with routes.workflow_start_guard(db, match_id):
                    db.add(AnalysisJob(match_id=match_id, stage="video_workflow", status="queued", progress=0,
                                       message="test"))
                    db.commit()
                outcomes.append("créé")
            except HTTPException as exc:
                outcomes.append(exc.status_code)
    threads = [threading.Thread(target=start) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(outcomes, key=str) == [409, "créé"]


def test_background_run_never_overlaps_and_drops_its_duplicate_job(monkeypatch, tmp_path):
    """Une tâche de fond arrivée pendant l'analyse du même match ne relance rien et retire son job en double."""
    import video_action_routes as routes
    from analysis_product_routes import UPLOAD_DIR
    match_id = _video_match(monkeypatch, _client())
    ran = []
    monkeypatch.setattr(routes, "_upload_analysis", lambda *a, **kw: ran.append(a))
    with SessionLocal() as db:
        dup = AnalysisJob(match_id=match_id, stage="video_workflow", status="queued", progress=0, message="double")
        db.add(dup); db.commit(); dup_id = dup.id
    part = UPLOAD_DIR / f"double_{uuid.uuid4().hex}.mp4"
    part.write_bytes(b"x")
    holder_in, release = threading.Event(), threading.Event()

    def holder():  # analyse « en cours » dans un autre fil
        assert routes._claim_run(match_id)
        holder_in.set(); release.wait(5)
        routes._release_run(match_id)
    t = threading.Thread(target=holder); t.start(); holder_in.wait(5)
    try:
        routes.upload_analysis_background(match_id, dup_id, False)
        routes.append_parts_background(match_id, dup_id, [part.name], ["Q3.mp4"], False)
        assert ran == []                                   # aucune 2ᵉ analyse concurrente
        assert not part.exists()                           # partie du doublon jamais assemblée : supprimée
        with SessionLocal() as db:
            assert db.get(AnalysisJob, dup_id) is None     # la page résultat suit l'analyse en cours
    finally:
        release.set(); t.join()
    # Le fil propriétaire peut, lui, enchaîner (assemblage des parties → analyse) : verrou réentrant.
    assert routes._claim_run(match_id) and routes._claim_run(match_id)
    routes._release_run(match_id)
    assert routes.workflow_active(SessionLocal(), match_id) is True
    routes._release_run(match_id)
    routes.upload_analysis_background(match_id, 0, False)
    assert len(ran) == 1


def test_append_refused_while_analysis_running_removes_uploaded_parts(monkeypatch):
    import video_action_routes as routes
    from analysis_product_routes import UPLOAD_DIR
    client = _client()
    match_id = _video_match(monkeypatch, client)
    monkeypatch.setattr(routes, "workflow_active", lambda db, mid: _calls.append(1) or len(_calls) > 1)
    _calls = []
    before = set(os.listdir(UPLOAD_DIR))
    r = client.post(f"/matches/{match_id}/video/append",
                    files={"video_file": ("q2.mp4", tiny_mp4(2), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 409
    assert set(os.listdir(UPLOAD_DIR)) - before == set()   # fichier reçu supprimé, pas d'orphelin
    with SessionLocal() as db:
        jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id)).all()
    assert len(jobs) == 1                                   # seulement le job de l'import initial
