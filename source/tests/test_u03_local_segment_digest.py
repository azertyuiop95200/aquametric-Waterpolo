"""U03 synthetic ISO BMFF fixtures; no decoded video or sports accuracy claim."""
import hashlib
import struct
from fastapi.testclient import TestClient
from main import app
import analysis_input_routes_v2 as inputs
from services import video_action_provider
from test_multivideo_spatial_report_2026_11 import register, create_match


def mp4_fixture(payload):
    # Minimal structurally bounded boxes; deliberately not a decodable movie.
    return struct.pack(">I4s4sI4s", 20, b"ftyp", b"isom", 0, b"isom") + struct.pack(">I4s", 8 + len(payload), b"mdat") + payload


def test_local_segments_preserve_bytes_and_reject_duplicate_retry(monkeypatch, tmp_path):
    monkeypatch.setattr(inputs, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(video_action_provider, "provider_configuration", lambda: {"configured": False})
    first = mp4_fixture(b"synthetic segment A")
    second = mp4_fixture(b"synthetic segment B")
    with TestClient(app) as client:
        register(client)
        mid = create_match(client)
        endpoint = f"/matches/{mid}/segments"
        def send(payload, name):
            return client.post(endpoint, data={"period": "1"},
                files={"video_file": (name, payload, "video/mp4")}, follow_redirects=False)
        assert send(first, "a.mp4").status_code == 303
        assert send(first, "renamed.mp4").status_code == 409
        assert len(list(tmp_path.iterdir())) == 1
        assert send(b"", "empty.mp4").status_code == 400
        assert send(second[:-1], "truncated.mp4").status_code == 400
        assert len(list(tmp_path.iterdir())) == 1
        assert send(second, "b.mp4").status_code == 303
        rows = client.get(f"/api/matches/{mid}/segments").json()["segments"]
        assert [r["part_index"] for r in rows] == [1, 2, 3]
        assert [r["period"] for r in rows] == [1, 1, 1]
        for row, expected in zip(rows[1:], (first, second)):
            response = client.get(row["play_url"])
            assert response.status_code == 200
            assert hashlib.sha256(response.content).digest() == hashlib.sha256(expected).digest()
        assert len(list(tmp_path.iterdir())) == 2


def test_committed_segment_survives_provider_configuration_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(inputs, "UPLOAD_DIR", tmp_path)
    def unavailable():
        raise RuntimeError("synthetic scheduling failure")
    monkeypatch.setattr(video_action_provider, "provider_configuration", unavailable)
    payload = mp4_fixture(b"synthetic committed segment")
    with TestClient(app, raise_server_exceptions=False) as client:
        register(client)
        mid = create_match(client)
        response = client.post(f"/matches/{mid}/segments", data={"period": "1"},
            files={"video_file": ("part.mp4", payload, "video/mp4")}, follow_redirects=False)
        assert response.status_code == 303
        rows = client.get(f"/api/matches/{mid}/segments").json()["segments"]
        assert len(rows) == 2
        playback = client.get(rows[-1]["play_url"])
        assert playback.status_code == 200
        assert playback.content == payload
        assert len(list(tmp_path.iterdir())) == 1
