"""P2-197 : le suivi 3D accepte les vidéos de caméscope (.mts…) comme l'import principal, converties en .mp4.

Avant : « Format vidéo non pris en charge » pour .mts / .ts / .mpg / .3gp alors que l'import principal les accepte
(P2-119). Lu directement par OpenCV, un flux MPEG-TS n'a qu'un nombre d'images estimé : la conversion se fait donc
AVANT la lecture ; un échec de conversion est refusé proprement (dossier nettoyé), jamais analysé.
"""
import asyncio
import io
import shutil
import subprocess

import pytest
from fastapi import HTTPException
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
