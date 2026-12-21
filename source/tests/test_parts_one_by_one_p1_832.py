"""P1-832 : assemblage de parties hétérogènes sur un petit serveur, un décodeur à la fois (504 -> 245 Mo pour 8 parties)."""
import os
import shutil
import subprocess

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import numpy as np
import pytest

from services import video_parts

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg absent")


def _part(path, size, rate, seconds, sound=None):
    """``sound`` : (début du bip, fin de la piste son) ; None = partie muette."""
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={size}:r={rate}:d={seconds}"]
    if sound:
        start, end = sound
        cmd += ["-f", "lavfi", "-i", f"aevalsrc='if(between(t,{start},{start}+0.2),0.8*sin(2*PI*1000*t),0)':s=44100:d={end}",
                "-c:a", "aac"]
    subprocess.run([*cmd, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _beeps(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f",
                          "s16le", "-"], capture_output=True, check=True).stdout
    loud = np.flatnonzero(np.abs(np.frombuffer(raw, dtype=np.int16)) > 3000) / 8000
    return [float(loud[0])] + [float(b) for a, b in zip(loud, loud[1:]) if b - a > 0.3]


def _frames(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                          "stream=nb_read_frames", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return int(out.stdout.strip().strip(","))


@pytest.fixture
def parts(tmp_path):
    return [_part(tmp_path / "a.mp4", "320x180", 30, 4, (1, 3)),  # son plus court que l'image
            _part(tmp_path / "b.mp4", "426x240", 25, 3),  # caméra muette
            _part(tmp_path / "c.mp4", "320x240", 50, 4, (2, 4)),
            _part(tmp_path / "d.mp4", "320x180", 30, 3, (1, 3))]


@pytest.mark.parametrize("small", ["0", "1"])
def test_same_timeline_and_whistles_aligned(monkeypatch, tmp_path, parts, small):
    monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", small)
    calls, real = [], video_parts._run
    monkeypatch.setattr(video_parts, "_run", lambda cmd, timeout: calls.append(cmd) or real(cmd, timeout))
    out = video_parts.concat_parts(parts, tmp_path / "out.mp4")
    assert out["method"] == "reencode"
    assert [round(r["offset"]) for r in out["parts"]] == [0, 4, 7, 11]
    assert abs(_frames(tmp_path / "out.mp4") - 14 * 25) <= 2
    beeps = _beeps(tmp_path / "out.mp4")
    assert len(beeps) == 3 and all(abs(b - e) < 0.12 for b, e in zip(beeps, (1, 9, 12))), beeps
    most = max(cmd.count("-i") for cmd in calls)
    assert most == (1 if small == "1" else 4)
    assert not [p for p in tmp_path.iterdir() if p.is_dir()]  # segments intermédiaires effacés


def test_insertion_also_one_by_one(monkeypatch, tmp_path, parts):
    monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", "1")
    first = video_parts.concat_parts([parts[0], parts[3]], tmp_path / "base.mp4", names=["Q1", "Q3"])
    calls, real = [], video_parts._run
    monkeypatch.setattr(video_parts, "_run", lambda cmd, timeout: calls.append(cmd) or real(cmd, timeout))
    out = video_parts.insert_parts(tmp_path / first["file"], [parts[2]], tmp_path / "full.mp4", names=["Q2"], position=1)
    beeps = _beeps(tmp_path / "full.mp4")
    assert len(beeps) == 3 and all(abs(b - e) < 0.12 for b, e in zip(beeps, (1, 6, 9))), beeps
    assert [r["name"] for r in out["parts"]] == ["Q1", "Q2", "Q3"]
    assert max(cmd.count("-i") for cmd in calls) == 1


def test_broken_sound_falls_back_to_picture_only(monkeypatch, tmp_path, parts):
    monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", "1")
    real = video_parts._run
    monkeypatch.setattr(video_parts, "_run", lambda cmd, timeout: "pcm_s16le" not in cmd and real(cmd, timeout))
    out = video_parts.concat_parts(parts, tmp_path / "out.mp4")
    assert abs(out["duration"] - 14) < 0.3
