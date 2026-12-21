"""P2-201 : modules du suivi 3D — nombre d'images négatif (WebM de navigateur sans durée) jamais lu comme une durée."""
import shutil
import subprocess

import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("scipy")
pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")


def _video(path, live: bool):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
           "testsrc=size=320x180:rate=25:duration=3", "-c:v", "libvpx", "-b:v", "300k", "-f", "webm"]
    if live:
        with path.open("wb") as fh:
            subprocess.run(cmd + ["pipe:1"], stdout=fh, check=True)
    else:
        subprocess.run(cmd + [str(path)], check=True)
    return path


def test_frame_count_unknown_for_live_recording_and_exact_otherwise(tmp_path):
    from tracking3d.videoinfo import duration_s, frame_count
    live = cv2.VideoCapture(str(_video(tmp_path / "live.webm", True)))
    assert frame_count(live, 25.0) is None and duration_s(live, 25.0) is None
    live.release()
    ok = cv2.VideoCapture(str(_video(tmp_path / "ok.webm", False)))
    assert duration_s(ok, 25.0) == pytest.approx(3.0, abs=0.1)
    ok.release()


def test_long_autocalibration_explains_unknown_duration(tmp_path):
    from tracking3d.autocalib import AutoCalibError, auto_calibrate_long
    with pytest.raises(AutoCalibError, match="Durée de la vidéo illisible"):
        auto_calibrate_long(str(_video(tmp_path / "live.webm", True)))
