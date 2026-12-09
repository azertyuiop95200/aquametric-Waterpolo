"""P2-203 : logiciel local — vidéos de caméscope (.mts, .ts, .mpg…) trouvées, acceptées et converties en .mp4 ;
enregistrement d'écran sans durée réparé ; le fichier d'origine de l'utilisateur n'est jamais modifié."""
import hashlib
import shutil
import subprocess

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("cv2")
ffmpeg_required = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")

import local_start_routes as lsr


def _make(path, fmt_args, codec):
    with path.open("wb") as fh:
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=320x180:rate=25:duration=6", *codec, *fmt_args, "pipe:1"],
                       stdout=fh, check=True)


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@ffmpeg_required
def test_mpeg_ts_from_camcorder_is_converted_and_probed(tmp_path):
    src_dir = tmp_path / "carte_sd"
    src_dir.mkdir()
    src = src_dir / "00001.MTS"
    _make(src, ["-f", "mpegts"], ["-c:v", "libx264", "-preset", "ultrafast"])
    before = _sha(src)
    job_dir = tmp_path / "job"
    dest = lsr._prepare_video(src, job_dir)
    assert dest.name == "video.mp4" and dest.exists()
    meta = lsr._probe(dest, job_dir)
    assert 5.0 <= meta["duration_s"] <= 7.0
    assert src.exists() and _sha(src) == before  # original intact


@ffmpeg_required
def test_live_webm_without_duration_is_repaired_not_refused(tmp_path):
    src = tmp_path / "ecran.webm"
    _make(src, ["-f", "webm"], ["-c:v", "libvpx", "-b:v", "300k"])
    before = _sha(src)
    job_dir = tmp_path / "job"
    meta = lsr._probe(lsr._prepare_video(src, job_dir), job_dir)
    assert 5.0 <= meta["duration_s"] <= 7.0
    assert _sha(src) == before


def test_scan_lists_camcorder_files(tmp_path, monkeypatch):
    for name in ("Q1.MTS", "Q2.m2ts", "Q3.mpg", "notes.txt"):
        (tmp_path / name).write_bytes(b"\0" * (lsr.MIN_VIDEO_BYTES + 1))
    monkeypatch.setattr(lsr, "video_folders", lambda: [tmp_path])
    names = sorted(v["name"] for v in lsr.find_videos())
    assert names == ["Q1.MTS", "Q2.m2ts", "Q3.mpg"]
