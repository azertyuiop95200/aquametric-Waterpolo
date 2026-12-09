"""P2-204 : parties vidéo triées en ordre naturel partout (Q2 avant Q10), y compris suivi 3D et logiciel local."""
import asyncio
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

from services.natural_order import natural_key


def test_natural_key_orders_numbers_as_numbers():
    names = ["Q10.mp4", "q2.MP4", "Q1.mp4", "partie 3.mov", "00011.MTS", "00009.MTS", "Q2b.mp4", "match.mp4", "12.mp4"]
    assert sorted(names, key=natural_key) == ["00009.MTS", "00011.MTS", "12.mp4", "match.mp4", "partie 3.mov",
                                              "Q1.mp4", "q2.MP4", "Q2b.mp4", "Q10.mp4"]
    # le dossier n'intervient pas ; clés toujours comparables (texte / nombre alternés)
    assert natural_key("/x/9/Q2.mp4") == natural_key("Q2.mp4")
    assert sorted(["a1", "1a", "", "a", "10"], key=natural_key) == ["", "1a", "10", "a", "a1"]


def test_tracking3d_multi_upload_keeps_natural_order(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import tracking3d_routes as t3d
    from db import SessionLocal
    from main import app
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    stored = []

    async def fake_store(video, d):
        stored.append(video.filename)
        d.mkdir(parents=True, exist_ok=True)
        (d / "video.mp4").write_bytes(b"x")
        return {"video_name": video.filename, "duration_s": 480.0}
    monkeypatch.setattr(t3d, "_store_video", fake_store)
    import local_start_routes
    monkeypatch.setattr(local_start_routes, "launch_match",
                        lambda db, user, jobs, a, b, request, title="": type("M", (), {"id": 1})())
    client = TestClient(app)
    email = f"p2204-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "T", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    names = [f"Q{i}.mp4" for i in (10, 2, 1, 11, 3)]
    files = [("video", (n, n.encode(), "video/mp4")) for n in names]
    data = {"mode": "tracking", "title": "Match", "team_a_name": "Blancs", "team_b_name": "Bleus"}
    r = client.post("/tracking-3d/new", data=data, files=files, follow_redirects=False)
    assert r.status_code == 303
    assert stored == ["Q1.mp4", "Q2.mp4", "Q3.mp4", "Q10.mp4", "Q11.mp4"]
