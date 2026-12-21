"""P2-197 : le suivi 3D accepte les vidéos de caméscope (.mts…) comme l'import principal, converties en .mp4.

Avant : « Format vidéo non pris en charge » pour .mts / .ts / .mpg / .3gp alors que l'import principal les accepte
(P2-119). Lu directement par OpenCV, un flux MPEG-TS n'a qu'un nombre d'images estimé : la conversion se fait donc
AVANT la lecture ; un échec de conversion est refusé proprement (dossier nettoyé), jamais analysé.
"""
import asyncio
import io
import os
import shutil
import subprocess
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

import tracking3d_routes as t3d


def _upload(name, data):
    return UploadFile(file=io.BytesIO(data), filename=name)


def test_unknown_extension_still_refused(tmp_path):
    with pytest.raises(HTTPException) as exc:
        asyncio.run(t3d._store_video(_upload("match.exe", b"x" * 10), tmp_path / "job"))
    assert exc.value.status_code == 400 and "mts" in exc.value.detail


def test_unreadable_mts_refused_and_folder_cleaned(tmp_path):
    d = tmp_path / "job"
    with pytest.raises(HTTPException) as exc:
        asyncio.run(t3d._store_video(_upload("Q1.MTS", b"pas une video" * 100), d))
    assert exc.value.status_code == 400 and "convertible" in exc.value.detail
    assert not d.exists()


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")
def test_camcorder_mts_converted_then_read(tmp_path):
    src = tmp_path / "src.mts"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=320x180:rate=25:duration=8", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-f", "mpegts", str(src)], check=True)
    d = tmp_path / "job"
    meta = asyncio.run(t3d._store_video(_upload("00012.MTS", src.read_bytes()), d))
    assert (d / "video.mp4").exists() and not list(d.glob("video.mts"))
    assert sorted(p.name for p in d.glob("video.*")) == ["video.mp4"]
    assert meta["video_name"] == "00012.MTS"
    assert abs(meta["duration_s"] - 8.0) <= 0.5 and meta["width"] == 320
    assert (d / "frame.jpg").exists()


def test_multi_file_failure_leaves_no_orphan_job(tmp_path, monkeypatch):
    """P2-198 : logiciel local, 3 fichiers dont le 2ᵉ illisible → 400 nommant le fichier, et AUCUNE analyse ni
    vidéo des fichiers précédents ne reste (avant : Q1 restait « uploaded » dans la liste, vidéo sur le disque)."""
    from db import SessionLocal
    from main import app
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")

    async def fake_store(video, d):
        if video.filename == "Q2.mp4":
            raise HTTPException(status_code=400, detail="Vidéo illisible.")
        d.mkdir(parents=True, exist_ok=True)
        (d / "video.mp4").write_bytes(b"x")
        return {"video_name": video.filename, "duration_s": 480.0}
    monkeypatch.setattr(t3d, "_store_video", fake_store)
    client = TestClient(app)
    email = f"p2198-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "T", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    files = [("video", (n, n.encode(), "video/mp4")) for n in ("Q1.mp4", "Q2.mp4", "Q3.mp4")]  # contenus distincts (P1-295)
    data = {"mode": "tracking", "title": "Match", "team_a_name": "Blancs", "team_b_name": "Bleus"}
    r = client.post("/tracking-3d/new", data=data, files=files, follow_redirects=False)
    assert r.status_code == 400 and "Q2.mp4" in r.text
    with SessionLocal() as db:
        from models import User
        user = db.query(User).filter_by(email=email).one()
        assert db.query(t3d.Tracking3DJob).filter_by(owner_id=user.id).count() == 0
    assert not list(tmp_path.glob("t3d/*/video.*"))
    # format inconnu : refusé avant tout enregistrement
    bad = [("video", ("Q1.mp4", b"x", "video/mp4")), ("video", ("notes.docx", b"x", "application/octet-stream"))]
    r = client.post("/tracking-3d/new", data=data, files=bad, follow_redirects=False)
    assert r.status_code == 400 and "notes.docx" in r.text


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")
def test_browser_recording_without_duration_gets_real_duration(tmp_path):
    """P2-199 : WebM écrit « en direct » (MediaRecorder, enregistrement d'écran) → avant : durée −9·10¹⁵ s."""
    src = tmp_path / "rec.webm"
    with src.open("wb") as fh:
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=320x180:rate=25:duration=6", "-c:v", "libvpx", "-b:v", "300k", "-f", "webm",
                        "pipe:1"], stdout=fh, check=True)
    meta = asyncio.run(t3d._store_video(_upload("capture.webm", src.read_bytes()), tmp_path / "job"))
    assert abs(meta["duration_s"] - 6.0) <= 0.3
