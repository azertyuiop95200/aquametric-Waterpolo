"""Parcours d'import vidéo unique (AnalysisJob) et rapport relié aux statistiques complètes."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from main import app
from db import SessionLocal
from models import AnalysisJob, Match, Team


def _client():
    client = TestClient(app)
    email = f"import-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Import", "email": email, "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    return client


def test_upload_queues_single_tracked_workflow_and_keeps_chosen_category(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    calls = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: calls.append("analysis"))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: calls.append("media"))
    client = _client()
    team_name = f"Equipe masculine {uuid.uuid4().hex[:6]}"
    r = client.post(
        "/matches",
        data={"team_name": team_name, "category": "Men", "opponent": "Adversaire", "video_url": ""},
        files={"video_file": ("match.mp4", b"fake-mp4-content", "video/mp4")},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    assert calls == ["analysis", "media"]
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert db.get(Team, match.team_id).category == "Men"
        jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id,
                                                   AnalysisJob.stage == "video_workflow")).all()
        assert len(jobs) == 1 and jobs[0].status == "complete" and jobs[0].progress == 100
        assert match.status == "analysis_ready"
    status = client.get(f"/api/premium/matches/{match_id}/status").json()
    assert status["status"] == "analysis_ready" and status["analysis_flow"] is True


def test_failed_upload_analysis_is_reported_not_hidden(monkeypatch):
    import services.complete_analysis_runner as complete

    def boom(*a, **kw):
        raise RuntimeError("vidéo illisible")
    monkeypatch.setattr(complete, "run_complete_analysis", boom)
    client = _client()
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files={"video_file": ("match.mp4", b"x", "video/mp4")},
        follow_redirects=False,
    )
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "failed" and db.get(Match, match_id).status == "analysis_failed"


def test_upload_rejects_non_video_content_type():
    client = _client()
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files={"video_file": ("match.mp4", b"MZ", "text/plain")},
        follow_redirects=False,
    )
    assert r.status_code == 400


def test_result_page_links_full_statistics_import_and_relaunch(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = _client()
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files={"video_file": ("match.mp4", b"fake", "video/mp4")},
        follow_redirects=False,
    )
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    page = client.get(f"/matches/{match_id}/analysis/result")
    assert page.status_code == 200
    html = page.text
    assert 'id="fullStatistics"' in html
    assert f'href="/matches/{match_id}/statistiques"' in html
    assert f'href="/matches/{match_id}/codage"' in html
    assert f'action="/matches/{match_id}/codage/import"' in html and 'name="files"' in html and "multiple" in html
    assert f'action="/matches/{match_id}/analysis/start"' in html
    # Le rapport statistique reste accessible et honnête sans codage.
    stats = client.get(f"/matches/{match_id}/statistiques")
    assert stats.status_code == 200 and "Aucun codage statistique" in stats.text
