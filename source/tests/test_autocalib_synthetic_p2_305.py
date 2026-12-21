"""P2-305 : calibration AUTOMATIQUE du bassin éprouvée de bout en bout, SANS simulation, sur une vidéo synthétique à
caméra connue (``tests/synthetic_autocalib_video.py`` : trépied qui panoramique, décor fixe, panneaux, ligne d'eau
rouge / jaune / verte du bord opposé, buts). Avant, tous les tests remplaçaient ``auto_calibrate_long`` par un faux.

Les seuils notent la précision MESURÉE sur ce banc (pas une promesse sur un vrai match) : bord opposé (où se trouve la
ligne d'eau) ~0,1 m, côté caméra ~0,4 m (jusqu'à ~0,8 m avec un décor coloré le long du bord) — non contrôlé par l'« erreur » d'ajustement que la calibration
rapporte (voir P1-340)."""
import numpy as np
import pytest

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
    assert max(far) < 0.2, far      # mesuré ~0,07 m (0,11 m avant P1-343)
    assert max(near) < 0.2, near    # mesuré ~0,11 m (0,16 avant P2-309, 0,41 m avant P1-343, 0,49 m avant P1-341)


def test_dense_run_bounds_are_the_samples_not_bin_edges():
    """P1-341 : les extrémités d'un segment coloré de la ligne d'eau sont les angles mesurés, pas les bords de cases de
    0,25° (arrondi de ~0,15° qui, la ligne d'eau étant une droite, décalait la caméra de ~1° et des dixièmes de m)."""
    from tracking3d.autocalib import _dense_run
    v = np.linspace(1.03, 3.97, 400)
    lo, hi, n = _dense_run(np.r_[v, 9.0])          # un pixel isolé loin du segment reste ignoré
    assert lo == pytest.approx(1.03) and hi == pytest.approx(3.97) and n == 400

