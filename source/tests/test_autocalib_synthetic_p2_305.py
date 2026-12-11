"""P2-305 : calibration AUTOMATIQUE du bassin éprouvée de bout en bout, SANS simulation, sur une vidéo synthétique à
caméra connue (``tests/synthetic_autocalib_video.py`` : trépied qui panoramique, décor fixe, panneaux, ligne d'eau
rouge / jaune / verte du bord opposé, buts). Avant, tous les tests remplaçaient ``auto_calibrate_long`` par un faux.

Les seuils notent la précision MESURÉE sur ce banc (pas une promesse sur un vrai match) : bord opposé (où se trouve la
ligne d'eau) ~0,3 m, côté caméra jusqu'à ~0,8 m — non contrôlé par l'« erreur » d'ajustement que la calibration
rapporte (voir P1-340)."""
import numpy as np

from analytics.pool import Pool
from services.tracking_setup import auto_points
from tests import synthetic_autocalib_video as sv


def test_auto_points_recover_known_camera(tmp_path):
    video = tmp_path / "bassin.mp4"
    truth = sv.render(video, duration_s=30.0, fps=5.0)
    pool = Pool.for_category("Women")
    key_s, points, quality = auto_points(video, pool, 0.0, None, 30.0)

    assert len(points) >= 8 and quality["images_recalees_pct"] >= 90 and quality["zone_jaune_m"] == 5.0
    assert np.linalg.norm(np.array(quality["camera_m"]) - np.array(sv.CENTER)) < 2.0
    cam = truth(key_s)
    far, near = [], []
    for u, v, x, y in points:
        X = np.asarray(cam.backproject_to_height(np.array([[u, v]]), 0.0)).reshape(-1)[:2]
        (far if y > pool.width / 2 else near).append(float(np.hypot(X[0] - x, X[1] - y)))
    assert far and near
    assert max(far) < 0.6, far
    assert max(near) < 1.2, near
