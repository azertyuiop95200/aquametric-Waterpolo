"""Assemblage réencodé : la piste son est gardée quand toutes les parties en ont (P2-72).

Sans son, la détection des sifflets (analyse rapide « avec audio ») ne trouvait rien sur un match
importé en plusieurs fichiers d'encodages différents ou complété par une partie insérée."""
import shutil
import subprocess

import pytest

from services.browser_capture_media import ffprobe_video
from services.video_parts import _has_audio, concat_parts, insert_parts

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, seconds, size="320x180", rate=15, audio=True):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
           f"testsrc=size={size}:rate={rate}:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=3500:duration={seconds}", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", str(path)]
    subprocess.run(cmd, check=True)
    return path


def _audio_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def test_reencoded_parts_keep_their_sound(tmp_path):
    a = _clip(tmp_path / "phone.mp4", 2, size="320x180", rate=15)
    b = _clip(tmp_path / "camera.mp4", 2, size="640x360", rate=30)
    manifest = concat_parts([a, b], tmp_path / "match.mp4")
    out = tmp_path / manifest["file"]
    assert manifest["method"] == "reencode"
    assert _has_audio(out)
    assert _audio_duration(out) == pytest.approx(4, abs=0.6)
    assert abs(ffprobe_video(out)["duration"] - 4) < 0.6


def test_part_without_sound_keeps_the_others_sound(tmp_path):
    """P2-196 : une partie muette ne supprime plus le son de tout le match (silence de remplissage aligné)."""
    a = _clip(tmp_path / "phone.mp4", 2, size="320x180", rate=15)
    b = _clip(tmp_path / "camera.mp4", 2, size="640x360", rate=30, audio=False)
    manifest = concat_parts([a, b], tmp_path / "match.mp4")
    out = tmp_path / manifest["file"]
    assert _has_audio(out)
    assert _audio_duration(out) == pytest.approx(4, abs=0.6)
    assert abs(ffprobe_video(out)["duration"] - 4) < 0.6
    assert [p["audio"] for p in manifest["parts"]] == [True, False]


def test_no_part_with_sound_assembles_video_only(tmp_path):
    a = _clip(tmp_path / "phone.mp4", 2, size="320x180", rate=15, audio=False)
    b = _clip(tmp_path / "camera.mp4", 2, size="640x360", rate=30, audio=False)
    manifest = concat_parts([a, b], tmp_path / "match.mp4")
    out = tmp_path / manifest["file"]
    assert not _has_audio(out)
    assert abs(ffprobe_video(out)["duration"] - 4) < 0.6
    assert [p["audio"] for p in manifest["parts"]] == [False, False]


def test_inserted_part_keeps_the_sound(tmp_path):
    q1 = _clip(tmp_path / "q1.mp4", 2)
    q3 = _clip(tmp_path / "q3.mp4", 2)
    first = concat_parts([q1, q3], tmp_path / "match.mp4", names=["Q1.mp4", "Q3.mp4"])
    existing = tmp_path / first["file"]
    q2 = _clip(tmp_path / "q2.mp4", 2, size="640x360", rate=30)
    manifest = insert_parts(existing, [q2], tmp_path / "match2.mp4", names=["Q2.mp4"], position=1)
    out = tmp_path / manifest["file"]
    assert _has_audio(out)
    assert _audio_duration(out) == pytest.approx(6, abs=0.8)
    assert abs(ffprobe_video(out)["duration"] - 6) < 0.8


def test_full_hd_parts_are_not_downscaled_to_720p(tmp_path):
    """P2-73 : une partie 1080p garde sa définition (suivi, numéros de bonnet, ballon)."""
    a = _clip(tmp_path / "cam.mp4", 1, size="1920x1080", rate=25, audio=False)
    b = _clip(tmp_path / "phone.mp4", 1, size="640x360", rate=30, audio=False)
    manifest = concat_parts([a, b], tmp_path / "match.mp4")
    meta = ffprobe_video(tmp_path / manifest["file"])
    assert manifest["method"] == "reencode"
    assert (meta["width"], meta["height"]) == (1920, 1080)
    small = concat_parts([b, _clip(tmp_path / "p2.mp4", 1, size="320x180", rate=15, audio=False)], tmp_path / "s.mp4")
    meta = ffprobe_video(tmp_path / small["file"])
    assert (meta["width"], meta["height"]) == (1280, 720)
