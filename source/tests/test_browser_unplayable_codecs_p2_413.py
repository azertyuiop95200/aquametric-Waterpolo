"""P2-413 : .mp4 / .mov dans un codec qu'aucun navigateur ne lit (ProRes, H.264 4:4:4 ou 10 bits, MPEG-4 partie 2)
réencodés en H.264 à l'import ; H.264 8 bits 4:2:0 et HEVC (décision P2-121) gardés tels quels."""
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from services.video_convert import (browser_unplayable, codec_label, convert_to_mp4, needs_conversion,
                                    probe_streams)

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, *video_args, audio=True):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
           "testsrc=size=320x180:rate=25:duration=2"]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac"]
    subprocess.run([*cmd, *video_args, str(path)], check=True)
    return path


def test_browser_unplayable_rules():
    assert browser_unplayable({"video": "prores"}) and browser_unplayable({"video": "mpeg4"})
    assert browser_unplayable({"video": "h264", "pix_fmt": "yuv444p"})
    assert browser_unplayable({"video": "h264", "pix_fmt": "yuv420p10le"})
    assert not browser_unplayable({"video": "h264", "pix_fmt": "yuv420p"})
    assert not browser_unplayable({"video": "h264", "pix_fmt": "yuvj420p"})
    assert not browser_unplayable({"video": "hevc", "pix_fmt": "yuv420p10le"})  # P2-121 : gardé
    assert not browser_unplayable({}) and not browser_unplayable({"video": None})
    assert codec_label({"video": "h264", "pix_fmt": "yuv444p"}) == "h264 yuv444p"


def test_prores_mov_is_reencoded_to_playable_h264(tmp_path):
    src = _clip(tmp_path / "match.mov", "-c:v", "prores_ks", "-pix_fmt", "yuv422p10le")
    assert needs_conversion(src)
    out, method = convert_to_mp4(src)
    info = probe_streams(out)
    assert method == "reencode" and out.suffix == ".mp4" and not src.exists()
    assert info["video"] == "h264" and info["pix_fmt"] == "yuv420p" and info["audio"] == "aac"
    assert abs(info["duration"] - 2) < 0.3 and not browser_unplayable(info)


def test_h264_444_mp4_is_reencoded_not_remuxed(tmp_path):
    src = _clip(tmp_path / "match.mp4", "-c:v", "libx264", "-pix_fmt", "yuv444p")
    assert probe_streams(src)["pix_fmt"] == "yuv444p" and needs_conversion(src)
    out, method = convert_to_mp4(src)
    info = probe_streams(out)
    # Même extension : le fichier converti prend un autre nom, l'original n'est supprimé qu'après vérification.
    assert method == "reencode" and out.name == "match_conv.mp4" and not src.exists()
    assert info["video"] == "h264" and info["pix_fmt"] == "yuv420p"


def test_playable_files_are_left_untouched(tmp_path):
    ok = _clip(tmp_path / "ok.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    assert not needs_conversion(ok)
    hevc = _clip(tmp_path / "iphone.mov", "-c:v", "libx265", "-pix_fmt", "yuv420p", "-x265-params", "log-level=none")
    assert not needs_conversion(hevc)
    assert not needs_conversion(tmp_path / "absent.mp4")


def test_stored_video_job_message_names_the_codec(tmp_path):
    from video_action_routes import _convert_stored_video
    _clip(tmp_path / "match.mov", "-c:v", "prores_ks")
    messages = []

    class Job(SimpleNamespace):
        def __setattr__(self, key, value):
            if key == "message":
                messages.append(value)
            super().__setattr__(key, value)
    db = SimpleNamespace(commit=lambda: None, rollback=lambda: None)
    match = SimpleNamespace(video_path="match.mov", status="")
    assert _convert_stored_video(db, match, Job(message="", status=""), tmp_path) is True
    assert match.video_path == "match.mp4" and (tmp_path / "match.mp4").is_file()
    assert not (tmp_path / "match.mov").exists()
    assert messages[0].startswith("Conversion de la vidéo .mov (codec prores) en H.264")
    assert probe_streams(tmp_path / "match.mp4")["pix_fmt"] == "yuv420p"


def test_upload_of_prores_mov_and_444_part_ends_with_playable_video(tmp_path, monkeypatch):
    """Parcours réel : fichier unique ProRes .mov, puis deux parties dont une H.264 4:4:4 → vidéo analysée lisible."""
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from main import app
    from models import AnalysisJob, Match
    from services.video_parts import read_manifest
    seen = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda db, match, *a, **kw: seen.append(match.video_path))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = TestClient(app)
    r = client.post("/register", data={"name": "Codec", "email": f"codec-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303

    prores = _clip(tmp_path / "p.mov", "-c:v", "prores_ks").read_bytes()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"video_file": ("match.mov", prores, "video/quicktime")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "complete", job.message
        assert match.video_path.endswith(".mp4") and seen == [match.video_path]
        info = probe_streams(UPLOAD_DIR / match.video_path)
    assert info["video"] == "h264" and info["pix_fmt"] == "yuv420p"

    seen.clear()
    q1 = _clip(tmp_path / "q1.mp4", "-c:v", "libx264", "-pix_fmt", "yuv444p").read_bytes()
    q2 = _clip(tmp_path / "q2.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p").read_bytes()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files=[("video_file", ("Q1.mp4", q1, "video/mp4")), ("video_file", ("Q2.mp4", q2, "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "complete", job.message
        assert seen == [match.video_path]
        video = UPLOAD_DIR / match.video_path
    info = probe_streams(video)
    assert info["video"] == "h264" and info["pix_fmt"] == "yuv420p" and abs(info["duration"] - 4) < 0.6
    assert [p["name"] for p in read_manifest(video)["parts"]] == ["Q1.mp4", "Q2.mp4"]


# P2-415 : vidéo entrelacée (caméscope AVCHD / HDV 1080i) désentrelacée à l'import, instants inchangés.

def _interlaced(path):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=320x240:rate=50:duration=2", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-vf", "tinterlace=interleave_top,fieldorder=tff", "-r", "25", "-c:v", "libx264", "-flags",
                    "+ildct+ilme", "-x264opts", "tff=1", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    return path


def _field_order(path):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=field_order",
                           "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize("name", ["camescope.mts", "camescope.mp4"])
def test_interlaced_video_is_deinterlaced_with_same_timing(tmp_path, name):
    src = tmp_path / name
    if src.suffix == ".mts":
        _interlaced(tmp_path / "raw.mp4")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(tmp_path / "raw.mp4"), "-c", "copy", str(src)],
                       check=True)
    else:
        _interlaced(src)
    info = probe_streams(src)
    assert info["interlaced"] and needs_conversion(src) and "entrelacée" in codec_label(info)
    out, method = convert_to_mp4(src)
    written = probe_streams(out)
    assert method == "reencode" and not written["interlaced"] and _field_order(out) in {"progressive", ""}
    assert abs(written["duration"] - info["duration"]) < 0.15 and not src.exists()


def test_interlaced_fallback_keeps_the_original_when_reencoding_fails(tmp_path, monkeypatch):
    import services.video_convert as vc
    src = _interlaced(tmp_path / "camescope.mp4")
    before = src.read_bytes()
    real = vc._run
    monkeypatch.setattr(vc, "_run", lambda cmd, *a, **kw: False if "libx264" in cmd else real(cmd, *a, **kw))
    out, method = vc.convert_to_mp4(src)
    assert (out, method) == (src, "unchanged") and src.read_bytes() == before
    assert not (tmp_path / "camescope_conv.mp4").exists()
