"""P2-25 : une analyse Tracking 3D terminée rattachée à un match — rapport statistique, export, propriété."""
import io
import json
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import Match


def _client():
    client = TestClient(app)
    email = f"tact-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "Tact", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    return client


def _match(client):
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                    follow_redirects=False)
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _job(owner_id, tmp_path, monkeypatch, status="done", with_json=True):
    import tracking3d_routes as t3d
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    with SessionLocal() as db:
        job = t3d.Tracking3DJob(owner_id=owner_id, token=uuid.uuid4().hex[:20], title="Q1 Granville", status=status)
        db.add(job)
        db.commit()
        folder = t3d._dir(job) / "resultats"
        folder.mkdir(parents=True, exist_ok=True)
        if with_json:
            (folder / "tactique.json").write_text(json.dumps({
                "couverture_pct": 80.0, "observations": ["Adv défend en zone sur la plupart des attaques."],
                "equipes": {"Adv": {"systemes_defensifs": [{"systeme": "zone", "part_pct": 70.0}],
                                    "situations_attaque_pct": {"attaque placée": 65.0}}}}), encoding="utf-8")
            (folder / "rapport_tactique.html").write_text("<html>tactique</html>", encoding="utf-8")
        return job.id


def test_link_tactics_to_match_report_and_export(tmp_path, monkeypatch):
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    job_id = _job(owner, tmp_path, monkeypatch)
    unfinished = _job(owner, tmp_path, monkeypatch, status="running")
    page = client.get(f"/matches/{match_id}/suivi").text
    assert 'id="tactique"' in page and f'<option value="{job_id}"' in page and f'value="{unfinished}"' not in page
    assert client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(unfinished)}).status_code == 404
    r = client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(job_id)}, follow_redirects=False)
    assert r.status_code == 303
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="tactique"' in report and "Adv défend en zone" in report and "à vérifier" in report
    assert f"/tracking-3d/jobs/{job_id}/files/rapport_tactique.html" in report and 'href="#tactique"' in report
    archive = client.get(f"/matches/{match_id}/analysis/export.zip")
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        names = z.namelist()
        assert any(n.endswith("/09_tactique/tactique.json") for n in names)
        assert any(n.endswith("/09_tactique/rapport_tactique.html") for n in names)
    # un autre compte ne peut ni rattacher cette tâche ni voir le match
    other = _client()
    other_match = _match(other)
    assert other.post(f"/matches/{other_match}/tactique/lier", data={"job_id": str(job_id)}).status_code == 404
    assert other.post(f"/matches/{match_id}/tactique/lier", data={"job_id": ""}).status_code == 404
    # détacher
    client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": ""})
    assert 'id="tactique"' not in client.get(f"/matches/{match_id}/statistiques").text
