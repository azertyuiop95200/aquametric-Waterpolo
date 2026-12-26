"""P2-1256 : une vidéo dont le DÉBUT se lit mais dont la fin manque (envoi / téléchargement / export interrompu, index
MP4 en tête de fichier) passait le contrôle des 12 premières images : le match était créé et l'analyse ne couvrait
qu'une partie du match en le présentant comme entier. Désormais refus immédiat, motif « fichier incomplet » nommé."""
import os
import shutil
import subprocess
import tempfile
import uuid
from functools import lru_cache
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from db import SessionLocal
from main import app
from models import Match

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


@lru_cache(maxsize=None)
def _faststart_mp4(seconds: int = 12, shade: str = "testsrc") -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "v.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{shade}=size=160x120:rate=25:d={seconds}",
                        "-c:v", "mpeg4", "-g", "25", "-movflags", "+faststart", str(out)], check=True, timeout=60)
        return out.read_bytes()


def _truncated() -> bytes:
    data = _faststart_mp4()
    return data[: len(data) // 2]


def _write(tmp_path, data, name="v.mp4"):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_truncated_extent_detects_missing_end(tmp_path):
    from services.video_readable import refusal_reason, refused_at_import, truncated_extent, video_decodes
    path = _write(tmp_path, _truncated())
    assert video_decodes(path)  # le début se lit : l'ancien contrôle l'acceptait
    readable, announced = truncated_extent(path)
    assert announced == pytest.approx(12, abs=0.5)
    assert 2 <= readable <= 9
    assert refused_at_import(path)
    reason = refusal_reason(path)
    assert reason.startswith("fichier incomplet") and "12 s" in reason


def test_complete_video_is_not_refused(tmp_path):
    from services.video_readable import refused_at_import, truncated_extent
    path = _write(tmp_path, _faststart_mp4())
    assert truncated_extent(path) is None and not refused_at_import(path)


def test_audio_longer_than_video_is_not_flagged(tmp_path):
    """La durée contrôlée est celle de la PISTE VIDÉO : un son plus long que l'image ne fait pas refuser le fichier."""
    from services.video_readable import refused_at_import, truncated_extent
    path = tmp_path / "av.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:d=8",
                    "-f", "lavfi", "-i", "sine=d=30", "-c:v", "mpeg4", "-c:a", "aac", str(path)], check=True, timeout=60)
    assert truncated_extent(path) is None and not refused_at_import(path)


def test_short_clip_is_not_checked(tmp_path, monkeypatch):
    from services import video_readable
    path = _write(tmp_path, _faststart_mp4(3, "testsrc2"))
    calls = []
    monkeypatch.setattr(video_readable, "_frame_at", lambda *a: calls.append(a) or False)
    assert video_readable.truncated_extent(path) is None and calls == []


def test_ffmpeg_doubt_never_refuses(tmp_path, monkeypatch):
    """Contrôle impossible (ffmpeg en erreur / délai) → fichier accepté : refus seulement sur constat certain."""
    from services import video_readable
    path = _write(tmp_path, _truncated())
    monkeypatch.setattr(video_readable, "_frame_at", lambda *a: None)
    assert video_readable.truncated_extent(path) is None


def _client(monkeypatch, calls):
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **kw: calls.append(a))
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **kw: calls.append(a))
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p21256-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    return client


def _count():
    with SessionLocal() as db:
        return db.scalar(select(func.count(Match.id)))


def test_new_match_with_truncated_video_is_refused_and_named(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client = _client(monkeypatch, calls)
    files_before, matches_before = set(os.listdir(UPLOAD_DIR)), _count()
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files={"video_file": ("match.mp4", _truncated(), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "« match.mp4 » : fichier incomplet" in r.text and "Aucun match n’a été créé" in r.text
    assert calls == [] and _count() == matches_before
    assert set(os.listdir(UPLOAD_DIR)) - files_before == set()


def test_new_match_with_complete_video_is_created(monkeypatch):
    calls = []
    client = _client(monkeypatch, calls)
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files={"video_file": ("match.mp4", _faststart_mp4(), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert len(calls) == 1
