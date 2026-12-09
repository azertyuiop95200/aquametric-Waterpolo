"""P2-199 : enregistrement sans durée (WebM de navigateur / d'écran) — durée jamais négative ni inventée."""
import shutil
import subprocess

import pytest

from services.video_duration import ensure_known_duration, opencv_duration, plausible_duration


def test_plausible_duration_rejects_negative_and_absurd_counts():
    assert plausible_duration(25.0, 200) == 8.0
    assert plausible_duration(25.0, -2.305843009213694e17) is None  # nombre d'images renvoyé par OpenCV
    assert plausible_duration(0, 100) is None and plausible_duration(float("nan"), 100) is None
    assert plausible_duration(25.0, float("inf")) is None and plausible_duration(25.0, 25 * 86400 * 2) is None
    assert plausible_duration(None, 10) is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")
def test_live_webm_without_duration_is_repaired_in_place(tmp_path):
    pytest.importorskip("cv2")
    path = tmp_path / "video.webm"
    with path.open("wb") as fh:  # écrit « en direct » (sortie non adressable) : ni durée ni index, comme MediaRecorder
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=320x180:rate=25:duration=6", "-c:v", "libvpx", "-b:v", "300k", "-f", "webm",
                        "pipe:1"], stdout=fh, check=True)
    assert opencv_duration(path) is None
    assert ensure_known_duration(path) is True
    assert abs(opencv_duration(path) - 6.0) <= 0.2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["video.webm"]


def test_unrepairable_file_left_untouched(tmp_path):
    pytest.importorskip("cv2")
    path = tmp_path / "video.webm"
    path.write_bytes(b"pas une video" * 50)
    assert ensure_known_duration(path) is False
    assert path.read_bytes() == b"pas une video" * 50 and sorted(p.name for p in tmp_path.iterdir()) == ["video.webm"]
