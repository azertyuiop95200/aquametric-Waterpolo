"""P1-414 : parties de même taille / cadence / son mais de codec différent (H.264 + HEVC, 8 bits 4:2:0 + 4:4:4)
jointes par copie de flux = seconde partie indécodable (match analysé à moitié) → réencodage commun obligatoire."""
import shutil
import subprocess

import pytest

from services.video_duration import video_format
from services.video_parts import concat_parts

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, *video_args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=320x240:rate=25:duration=3", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-c:a", "aac", *video_args, str(path)], check=True)
    return path


def _decoded_frames(path):
    run = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
                         capture_output=True, text=True)
    frames = [line for line in run.stdout.splitlines() if line and not line.startswith("#")]
    return len(frames), run.stderr.strip()


def test_video_format_reads_codec_profile_and_pixels(tmp_path):
    h264 = _clip(tmp_path / "a.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    hevc = _clip(tmp_path / "b.mp4", "-c:v", "libx265", "-pix_fmt", "yuv420p", "-x265-params", "log-level=none")
    assert video_format(h264)[0] == "h264" and video_format(h264)[2] == "yuv420p"
    assert video_format(hevc)[0] == "hevc" and video_format(hevc)[2] == "yuv420p"
    assert video_format(tmp_path / "absent.mp4") == ()


@pytest.mark.parametrize("second", [
    ("-c:v", "libx265", "-pix_fmt", "yuv420p", "-x265-params", "log-level=none"),
    ("-c:v", "libx264", "-pix_fmt", "yuv444p"),
])
def test_mixed_codec_parts_are_reencoded_and_fully_decodable(tmp_path, second):
    q1 = _clip(tmp_path / "q1.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    q2 = _clip(tmp_path / "q2.mp4", *second)
    manifest = concat_parts([q1, q2], tmp_path / "match.mp4")
    assert manifest["method"] == "reencode"
    frames, errors = _decoded_frames(tmp_path / manifest["file"])
    # 2 × 3 s à 25 i/s : toutes les images des deux parties décodées, sans erreur (avant : moitié indécodable).
    assert frames >= 148 and not errors, errors[:300]
    assert video_format(tmp_path / manifest["file"])[:1] == ("h264",)


def test_identical_parts_are_still_joined_by_stream_copy(tmp_path):
    q1 = _clip(tmp_path / "q1.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    q2 = _clip(tmp_path / "q2.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    manifest = concat_parts([q1, q2], tmp_path / "match.mp4")
    assert manifest["method"] == "copy"
    frames, errors = _decoded_frames(tmp_path / manifest["file"])
    assert frames >= 148 and not errors
