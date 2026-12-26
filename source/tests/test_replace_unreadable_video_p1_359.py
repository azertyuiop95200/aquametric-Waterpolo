"""P1-359 : fichier vidéo importé illisible → remplaçable par une version lisible, sans recréer le match.

Avant : la page disait « importe-la de nouveau » mais /video/attach répondait 409 (« déjà une vidéo importée ») et
« Ajouter des parties » assemblait avec le fichier illisible : seule issue, recréer le match (codage perdu)."""
import os
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import select

from main import app
from db import SessionLocal
from models import AnalysisJob, Match


def _client():
    client = TestClient(app)
    email = f"replace-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Replace", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    return client


def _readable_mp4(tmp_path: Path) -> bytes:
    import cv2
    path = tmp_path / "ok.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    for i in range(10):
        writer.write(np.full((48, 64, 3), (i * 20) % 255, dtype=np.uint8))
    writer.release()
    return path.read_bytes()


def _unreadable_match(client, monkeypatch, calls):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences

    def run(*a, **kw):
        calls.append("analysis")
        if len(calls) == 1:
            raise RuntimeError("Video metadata is present but frames cannot be decoded/searched reliably.")
    monkeypatch.setattr(complete, "run_complete_analysis", run)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    import services.video_readable as _vr  # P2-1255 : fichier qui passe le contrôle d’import (création seulement)
    with monkeypatch.context() as patch:
        patch.setattr(_vr, "refused_at_import", lambda path: False)
        r = client.post("/matches", data={"team_name": f"Lille {uuid.uuid4().hex[:6]}", "opponent": "Nice", "video_url": ""},
                        files={"video_file": ("match.mp4", os.urandom(4096), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])


def test_unreadable_video_is_replaced_and_reanalysed(monkeypatch, tmp_path):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client = _client()
    match_id = _unreadable_match(client, monkeypatch, calls)
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.status == "analysis_failed"
        old = UPLOAD_DIR / Path(match.video_path).name
    assert old.is_file()
    page = client.get(f"/matches/{match_id}/analysis/result")
    assert 'id="replaceMatchVideo"' in page.text and 'id="stepVideoUnreadable"' in page.text
    assert 'id="appendMatchVideo"' not in page.text  # ajouter à un fichier illisible ne marcherait pas
    # L'import « normal » reste refusé (une vidéo est déjà rattachée)…
    assert client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("ok.mp4", _readable_mp4(tmp_path), "video/mp4")},
                       follow_redirects=False).status_code == 409
    # … le remplacement, lui, est accepté et relance l'analyse.
    r = client.post(f"/matches/{match_id}/video/replace",
                    files={"video_file": ("ok.mp4", _readable_mp4(tmp_path), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert calls == ["analysis", "analysis"]
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        new = UPLOAD_DIR / Path(match.video_path).name
        assert new != old and new.is_file() and match.status == "analysis_ready"
        jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id,
                                                   AnalysisJob.stage == "video_workflow").order_by(AnalysisJob.id)).all()
        assert [j.status for j in jobs] == ["failed", "complete"]
    assert not old.exists()  # le fichier illisible n'encombre plus le stockage
    page = client.get(f"/matches/{match_id}/analysis/result")
    assert 'id="replaceMatchVideo"' not in page.text and 'id="appendMatchVideo"' in page.text


def test_readable_video_is_never_replaced_and_other_users_are_refused(monkeypatch, tmp_path):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = _client()
    r = client.post("/matches", data={"team_name": f"Lille {uuid.uuid4().hex[:6]}", "opponent": "Nice", "video_url": ""},
                    files={"video_file": ("match.mp4", _readable_mp4(tmp_path), "video/mp4")}, follow_redirects=False)
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        before = db.get(Match, match_id).video_path
    r = client.post(f"/matches/{match_id}/video/replace",
                    files={"video_file": ("autre.mp4", _readable_mp4(tmp_path), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 409 and "lisible" in r.text
    other = _client()
    r = other.post(f"/matches/{match_id}/video/replace",
                   files={"video_file": ("autre.mp4", _readable_mp4(tmp_path), "video/mp4")}, follow_redirects=False)
    assert r.status_code in (403, 404)
    with SessionLocal() as db:
        assert db.get(Match, match_id).video_path == before
    assert 'id="replaceMatchVideo"' not in client.get(f"/matches/{match_id}/analysis/result").text


def test_unreadable_detection(tmp_path):
    from services.video_readable import video_decodes
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(os.urandom(2048))
    good = tmp_path / "good.mp4"
    good.write_bytes(_readable_mp4(tmp_path))
    assert video_decodes(good) and not video_decodes(bad) and not video_decodes(tmp_path / "absent.mp4")
