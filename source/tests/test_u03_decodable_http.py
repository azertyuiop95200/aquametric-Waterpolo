"""U03 HTTP contract with genuinely decodable synthetic MP4s, no paid provider."""
import hashlib
import shutil
import subprocess
import pytest
from fastapi.testclient import TestClient
from main import app
import analysis_input_routes_v2 as inputs
from services import video_action_provider
from test_multivideo_spatial_report_2026_11 import register, create_match

@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg unavailable")
def test_real_mp4_segment_retry_order_and_playback(monkeypatch, tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(inputs, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(video_action_provider, "provider_configuration", lambda: {"configured": False})
    payloads = []
    for color in ("red", "blue"):
        path = tmp_path / (color + ".mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=c=" + color + ":s=64x64:r=10", "-t", "1",
                        "-c:v", "mpeg4", str(path)], check=True, timeout=20)
        payloads.append(path.read_bytes())
    first, second = payloads
    assert hashlib.sha256(first).digest() != hashlib.sha256(second).digest()
    with TestClient(app) as client:
        register(client)
        mid = create_match(client)
        def send(data, name):
            return client.post(f"/matches/{mid}/segments", data={"period": "1"},
                files={"video_file": (name, data, "video/mp4")}, follow_redirects=False)
        assert send(first, "a.mp4").status_code == 303
        assert send(first, "retry.mp4").status_code == 409
        assert send(second[:-1], "broken.mp4").status_code == 400
        assert len(list(uploads.iterdir())) == 1
        assert send(second, "b.mp4").status_code == 303
        rows = client.get(f"/api/matches/{mid}/segments").json()["segments"]
        assert [r["part_index"] for r in rows] == [1, 2, 3]
        assert len(rows[1:]) == len(payloads)
        assert len({r["play_url"] for r in rows[1:]}) == len(payloads)
        for i, (row, expected) in enumerate(zip(rows[1:], payloads)):
            response = client.get(row["play_url"])
            assert response.status_code == 200
            assert hashlib.sha256(response.content).digest() == hashlib.sha256(expected).digest()
            path = tmp_path / f"replayed-{i}.mp4"
            path.write_bytes(response.content)
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path),
                            "-f", "null", "-"], check=True, timeout=20)
        assert len(list(uploads.iterdir())) == 2
