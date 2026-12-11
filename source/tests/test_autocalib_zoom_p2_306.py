"""P2-306 (P0-14 : caméra sur trépied qui panoramique ET zoome) : calibration automatique éprouvée sur le banc P2-305
avec une focale qui varie de ×1 à ×1,5 pendant le panoramique (deux cycles de zoom en 30 s).

Mesuré (passage 191) : focale retrouvée à ~2 px près sur 760–1140 px, bord opposé ~0,09 m, côté caméra ~0,26 m ;
avec un zoom ×2 : côté caméra ~0,5 m (moins d'images voient les deux extrémités de la ligne d'eau)."""
import numpy as np

from tests import synthetic_autocalib_video as sv
from tracking3d.autocalib import auto_calibrate


def test_auto_calibration_follows_zoom(tmp_path):
    video = tmp_path / "zoom.mp4"
    truth = sv.render(video, duration_s=30.0, fps=5.0, zoom=0.5)
    track = auto_calibrate(video)

    focal_err, far, near = [], [], []
    for t in track.times[::5]:
        cam, ref = track.camera_at(t), truth(t)
        focal_err.append(abs(cam.K[0, 0] - ref.K[0, 0]))
        for x in np.arange(0.0, 25.1, 2.5):
            for y in (1.0, 19.0):
                uv = ref.project(np.array([[x, y, 0.0]]))
                if not (0 <= uv[0, 0] < sv.W_PX and 0 <= uv[0, 1] < sv.H_PX):
                    continue
                X = np.asarray(cam.backproject_to_height(uv, 0.0)).reshape(-1)[:2]
                (far if y > 10 else near).append(float(np.hypot(X[0] - x, X[1] - y)))
    assert max(focal_err) < 6.0, focal_err          # mesuré ≤ 2,2 px (focale 760 -> 1140 px)
    assert far and near
    assert max(far) < 0.2, max(far)                  # mesuré ~0,11 m
    assert max(near) < 0.6, max(near)                # mesuré ~0,42 m (0,51 sans focale dans la pondération)
