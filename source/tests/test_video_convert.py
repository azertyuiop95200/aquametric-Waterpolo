"""P2-119 : vidéos .mkv / .avi converties en .mp4 lisible dans le rapport (remux sans perte si possible)."""
import shutil
import subprocess

import pytest

from services.video_convert import VideoConvertError, convert_to_mp4, needs_conversion, probe_streams

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, codec, seconds=2, audio=None):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
           f"testsrc=size=320x180:rate=15:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", audio]
    cmd += ["-c:v", codec, "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return path


def test_needs_conversion_only_for_non_browser_containers():
    assert needs_conversion("a.MKV") and needs_conversion("b.avi") and needs_conversion("c.mts")
    assert not needs_conversion("a.mp4") and not needs_conversion("b.webm") and not needs_conversion("c.mov")


def test_h264_mkv_is_remuxed_without_reencoding(tmp_path):
    src = _clip(tmp_path / "match.mkv", "libx264", audio="aac")
    out, method = convert_to_mp4(src)
    assert method == "remux" and out.suffix == ".mp4" and not src.exists()
    info = probe_streams(out)
    assert info["video"] == "h264" and info["audio"] == "aac" and abs(info["duration"] - 2) < 0.3


def test_mpeg4_avi_is_reencoded_to_h264(tmp_path):
    src = _clip(tmp_path / "match.avi", "mpeg4", audio="pcm_s16le")
    out, method = convert_to_mp4(src)
    info = probe_streams(out)
    assert method == "reencode" and info["video"] == "h264" and info["audio"] == "aac"
    assert abs(info["duration"] - 2) < 0.3 and not src.exists()


def test_unreadable_file_raises_french_error_and_keeps_nothing(tmp_path):
    src = tmp_path / "match.mkv"
    src.write_bytes(b"pas une video")
    with pytest.raises(VideoConvertError, match="piste vidéo"):
        convert_to_mp4(src)
    assert not (tmp_path / "match.mp4").exists()


def test_existing_mp4_with_same_name_is_not_overwritten(tmp_path):
    src = _clip(tmp_path / "match.mkv", "libx264")
    (tmp_path / "match.mp4").write_bytes(b"autre")
    out, _ = convert_to_mp4(src)
    assert out.name == "match_conv.mp4" and (tmp_path / "match.mp4").read_bytes() == b"autre"
