"""Assemblage de plusieurs fichiers vidéo d'un même match (agent P0-4)."""
import shutil
import subprocess

import pytest

from services.browser_capture_media import ffprobe_video
from services.video_parts import VideoPartsError, concat_parts, part_at, read_manifest

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, seconds, size="320x180", rate=15):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size={size}:rate={rate}:duration={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_same_encoding_parts_are_copied_with_offsets(tmp_path):
    a, b = _clip(tmp_path / "q1.mp4", 2), _clip(tmp_path / "q2.mp4", 3)
    out = tmp_path / "match.mp4"
    manifest = concat_parts([a, b], out, names=["Q1.mp4", "Q2.mp4"])
    assert manifest["method"] == "copy"
    assert abs(ffprobe_video(out)["duration"] - 5) < 0.5
    assert [p["offset"] for p in manifest["parts"]] == [0.0, pytest.approx(2.0, abs=0.2)]
    assert read_manifest(out)["parts"][1]["name"] == "Q2.mp4"
    hit = part_at(manifest, 3.0)
    assert hit["name"] == "Q2.mp4" and hit["local_second"] == pytest.approx(1.0, abs=0.2)


def test_different_encodings_are_reencoded_not_truncated(tmp_path):
    a = _clip(tmp_path / "phone.mp4", 2, size="320x180", rate=15)
    b = _clip(tmp_path / "camera.mp4", 2, size="640x360", rate=30)
    out = tmp_path / "match.mp4"
    manifest = concat_parts([a, b], out)
    assert manifest["method"] == "reencode"
    assert abs(ffprobe_video(out)["duration"] - 4) < 0.6
    assert manifest["duration"] == pytest.approx(manifest["expected_duration"], abs=0.6)


def test_unreadable_part_is_an_explicit_error(tmp_path):
    a = _clip(tmp_path / "q1.mp4", 1)
    bad = tmp_path / "q2.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(VideoPartsError, match="Partie 2"):
        concat_parts([a, bad], tmp_path / "m.mp4")
    with pytest.raises(VideoPartsError):
        concat_parts([a], tmp_path / "m.mp4")
