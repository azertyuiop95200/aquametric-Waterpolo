"""P1-294 : parties / vidéo enregistrées par un navigateur (WebM sans durée ni index) acceptées à l'import."""
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")


def _live_webm(path: Path, seconds: int = 4) -> Path:
    with path.open("wb") as fh:  # sortie non adressable : ni durée ni index, comme MediaRecorder
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"testsrc=size=320x180:rate=25:duration={seconds}", "-c:v", "libvpx", "-b:v", "300k",
                        "-f", "webm", "pipe:1"], stdout=fh, check=True)
    return path


def test_browser_recorded_parts_are_assembled_instead_of_refused(tmp_path):
    pytest.importorskip("cv2")
    from services.browser_capture_media import ffprobe_video
    from services.video_parts import concat_parts
    parts = [_live_webm(tmp_path / "q1.webm"), _live_webm(tmp_path / "q2.webm")]
    assert ffprobe_video(parts[0])["ok"] is False  # avant : « Partie 1 illisible », import refusé
    manifest = concat_parts(parts, tmp_path / "match.webm", names=["q1.webm", "q2.webm"])
    assert [row["duration"] for row in manifest["parts"]] == pytest.approx([4.0, 4.0], abs=0.2)
    assert manifest["parts"][1]["offset"] == pytest.approx(4.0, abs=0.2)
    assert manifest["duration"] == pytest.approx(8.0, abs=0.3)


def test_single_browser_recording_gets_a_duration_before_analysis(tmp_path):
    pytest.importorskip("cv2")
    pytest.importorskip("fastapi")
    from services.video_duration import opencv_duration
    from video_action_routes import _convert_stored_video
    video = _live_webm(tmp_path / "u1_t1_abc.webm", 5)
    assert opencv_duration(video) is None
    db = SimpleNamespace(commit=lambda: None)
    match = SimpleNamespace(video_path=video.name, status="analysis_running")
    job = SimpleNamespace(status="running", message="")
    assert _convert_stored_video(db, match, job, tmp_path) is True
    assert match.video_path == video.name
    assert opencv_duration(video) == pytest.approx(5.0, abs=0.2)


def test_forgotten_browser_recorded_part_can_be_inserted(tmp_path):
    pytest.importorskip("cv2")
    from services.video_parts import concat_parts, insert_parts
    q1 = tmp_path / "q1.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=320x180:rate=25:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(q1)], check=True)
    q3 = tmp_path / "q3.mp4"
    shutil.copy(q1, q3)
    existing = tmp_path / "match.mp4"
    concat_parts([q1, q3], existing, names=["q1.mp4", "q3.mp4"])
    q2 = _live_webm(tmp_path / "q2.webm", 4)
    manifest = insert_parts(existing, [q2], tmp_path / "match2.mp4", names=["q2.webm"], position=1)
    assert [row["name"] for row in manifest["parts"]] == ["q1.mp4", "q2.webm", "q3.mp4"]
    assert manifest["inserted_duration"] == pytest.approx(4.0, abs=0.2)
    assert manifest["duration"] == pytest.approx(10.0, abs=0.4)
