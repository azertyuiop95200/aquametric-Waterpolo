"""Correction de la hauteur de la tête au-dessus de l'eau (P0-10 e) : géométrie vérifiée sur une caméra connue."""
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from analytics import head_height
from analytics.pool import apply_h, fit_homography

W, H = 1920, 1080


def _camera(center=(12.5, -9.0, 5.0), target=(12.5, 10.0, 0.0), f=1400.0):
    C = np.asarray(center, float)
    z = np.asarray(target, float) - C
    z /= np.linalg.norm(z)
    x = np.cross(z, [0, 0, 1.0]); x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.vstack([x, y, z])
    K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1]])
    return K, R, -R @ C


def _project(cam, X):
    K, R, t = cam
    p = K @ (R @ np.asarray(X, float) + t)
    return p[:2] / p[2]


def _calibration(cam, noise_px=0.0, seed=0):
    rng = np.random.default_rng(seed)
    pool = [(0, 0), (25, 0), (25, 20), (0, 20), (12.5, 20), (2, 20), (23, 20), (12.5, 0)]
    uv = [_project(cam, (x, y, 0)) + rng.normal(0, noise_px, 2) for x, y in pool]
    Hm, _ = fit_homography(uv, pool)
    return Hm


def test_camera_is_recovered_from_the_calibration_homography():
    cam = _camera()
    found, why = head_height.camera_from_homography(_calibration(cam), (W, H))
    assert why is None
    assert found["hauteur_m"] == pytest.approx(5.0, abs=0.05)
    assert found["pied"] == pytest.approx((12.5, -9.0), abs=0.1)
    assert found["focale_px"] == pytest.approx(1400, rel=0.02)


@pytest.mark.parametrize("point", [(4.0, 15.0), (20.0, 3.0), (12.5, 18.0)])
def test_head_above_water_is_brought_back_to_its_true_position(point):
    cam = _camera()
    Hm = _calibration(cam, noise_px=1.0)
    found, _ = head_height.camera_from_homography(Hm, (W, H))
    head = 0.12
    on_plane = apply_h(Hm, [_project(cam, (*point, head))])[0]
    raw_error = np.hypot(*(on_plane - point))
    fixed = head_height.correct_points([on_plane], found, head)[0]
    assert raw_error > 0.15                                 # sans correction : position trop loin de la caméra
    assert np.hypot(*(fixed - point)) < 0.25 * raw_error    # corrigée : erreur divisée par plus de 4


def test_no_correction_when_the_camera_is_not_plausible():
    # Homographie affine (vue « de face », sans perspective) : focale non estimable -> rien n'est corrigé.
    Hm = np.array([[0.02, 0, 0], [0, 0.02, 0], [0, 0, 1.0]])
    found, why = head_height.camera_from_homography(Hm, (W, H))
    assert found is None and why
    pts = [[5.0, 5.0]]
    assert head_height.correct_points(pts, found, 0.12).tolist() == pts
    assert head_height.describe(found, why, 0.12).startswith("non appliquée")


def test_calibration_of_the_site_asks_for_the_correction():
    from analytics.pool import Pool
    from services.tracking_setup import validate_calibration
    cam = _camera()
    pool_pts = [(0, 20), (25, 20), (12.5, 20), (10, 5), (15, 5), (12.5, 0)]
    points = [[*map(float, _project(cam, (x, y, 0))), float(x), float(y)] for x, y in pool_pts]
    cal = validate_calibration({"image_cle_s": 0, "points": points}, Pool.for_category("femmes"), (W, H), 60)
    assert cal["hauteur_tete_m"] == head_height.DEFAULT_HEAD_HEIGHT_M


def test_merged_parts_keep_the_correction_note_of_each_part():
    from services.tracking_setup import merge_segment_results
    res = {"frames": [{"t": 1.0, "players": []}], "tracks": {},
           "quality": {"images": 1, "correction_hauteur_tete": "appliquée : test"}}
    merged = merge_segment_results([({"partie": 1, "debut_s": 0.0, "fin_s": 60.0}, res)])
    assert merged["quality"]["correction_hauteur_tete"] == "Partie 1 : appliquée : test"
