"""P1-411 : suivi vidéo du match sur un fichier à pixels NON CARRÉS (HDV 1440×1080 en 4:3, DV…).

L'homographie plane absorbe l'écrasement, mais la caméra retrouvée (correction de la hauteur des têtes) et la
calibration automatique supposent des pixels carrés. Avant : caméra refusée ou fausse, repères automatiques faux."""
import shutil
import subprocess

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from analytics import head_height  # noqa: E402
from analytics.pool import Pool  # noqa: E402
from tests.test_analytics_head_height import H as IMG_H, W as IMG_W, _calibration, _camera  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")


def test_camera_recovered_from_anamorphic_homography():
    cam = _camera()
    Hm = _calibration(cam)  # image en pixels carrés 1920×1080
    aspect = 4.0 / 3.0
    H_stored = Hm @ np.diag([aspect, 1.0, 1.0])  # même vue stockée en 1440×1080 (x ÷ 4/3)
    size = (int(IMG_W / aspect), IMG_H)
    wrong, why = head_height.camera_from_homography(H_stored, size)
    assert wrong is None or abs(wrong["hauteur_m"] - 5.0) > 0.3  # avant : refusée ou fausse
    found, why = head_height.camera_from_homography(H_stored, size, pixel_aspect=aspect)
    assert why is None
    assert found["hauteur_m"] == pytest.approx(5.0, abs=0.05)
    assert found["pied"] == pytest.approx((12.5, -9.0), abs=0.1)
    assert found["focale_px"] == pytest.approx(1400, rel=0.02)
    same, _ = head_height.camera_from_homography(Hm, (IMG_W, IMG_H), pixel_aspect=1.0)
    assert same["hauteur_m"] == pytest.approx(found["hauteur_m"], abs=1e-6)
    for bad in (None, 0, -1, float("nan"), "x"):
        assert head_height.camera_from_homography(Hm, (IMG_W, IMG_H), pixel_aspect=bad)[0] is not None


@needs_ffmpeg
def test_square_pixel_window_is_a_temporary_copy(tmp_path):
    from services.video_duration import square_pixel_window
    video = tmp_path / "hdv.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=720x540:rate=25:duration=6,setsar=4/3", "-pix_fmt", "yuv420p", str(video)], check=True)
    before = video.read_bytes()
    out, shift, aspect = square_pixel_window(video, 2.0, 5.0, tmp_path)
    assert shift == 2.0 and aspect == pytest.approx(4 / 3) and out != video
    cap = cv2.VideoCapture(str(out))
    assert (cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (960, 540)
    assert cap.get(cv2.CAP_PROP_FRAME_COUNT) == pytest.approx(75, abs=2)
    cap.release()
    assert video.read_bytes() == before
    square = tmp_path / "sq.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1",
                    "-pix_fmt", "yuv420p", str(square)], check=True)
    assert square_pixel_window(square, 0.0, 1.0, tmp_path) == (square, 0.0, 1.0)


@needs_ffmpeg
def test_auto_points_on_anamorphic_video_are_in_stored_pixels(tmp_path):
    from services.tracking_setup import auto_points
    from tests import synthetic_autocalib_video as sv
    square = tmp_path / "bassin.mp4"
    truth = sv.render(square, duration_s=30.0, fps=5.0)
    stored = tmp_path / "bassin_hdv.mp4"  # même vidéo stockée écrasée, rapport des pixels 4:3
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(square), "-vf",
                    "scale=trunc(iw*3/8)*2:ih,setsar=4/3", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
                    str(stored)], check=True)
    cap = cv2.VideoCapture(str(stored))
    sw = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    cap.release()
    cap = cv2.VideoCapture(str(square))
    fw = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    cap.release()
    pool = Pool.for_category("Women")
    key_s, points, quality = auto_points(stored, pool, 0.0, None, 30.0)
    assert len(points) >= 8
    cam = truth(key_s)
    errs = []
    for u, v, x, y in points:
        assert 0 <= u <= sw  # repères dans l'image STOCKÉE (celle que lit le suivi)
        X = np.asarray(cam.backproject_to_height(np.array([[u * fw / sw, v]]), 0.0)).reshape(-1)[:2]
        errs.append(float(np.hypot(X[0] - x, X[1] - y)))
    assert max(errs) < 0.3, errs
