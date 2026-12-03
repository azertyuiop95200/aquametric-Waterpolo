"""Cas rencontrés sur le vrai match GWP–CNM (caméra qui pivote et zoome) qui faisaient échouer l'analyse."""
import numpy as np

from tracking3d.config import Config
from tracking3d.detect import Detector, field_masks, goal_mask
from tracking3d.synthetic import look_at
from tracking3d.autocalib import _rotation_from_matches


def test_goal_behind_or_beside_camera_does_not_crash_masks():
    cfg = Config()
    # gros plan (zoom fort) vers le coin droit : un but est hors champ, sa projection fait planter OpenCV
    cam = look_at([10.03, -3.92, 4.56], [27.62, 2.87, 0.0], 5940, (1920, 1080))
    m = goal_mask(cam, cfg)
    assert m.shape == (1080, 1920)
    water, vol = field_masks(cam, cfg)
    assert water.shape == (1080, 1920) and vol.any()
    Detector(cam, cfg).set_camera(cam)          # construit les masques à chaque image : ne doit plus lever


def test_random_zoomed_cameras_never_crash_masks():
    cfg = Config()
    rng = np.random.default_rng(0)
    for _ in range(400):
        cam = look_at([rng.uniform(-2, 27), rng.uniform(-12, -1), rng.uniform(1, 6)],
                      [rng.uniform(-5, 30), rng.uniform(0, 25), 0.0], rng.uniform(400, 8000), (1920, 1080))
        goal_mask(cam, cfg)
        field_masks(cam, cfg)


def test_degenerate_homography_keeps_previous_rotation():
    K = np.array([[600.0, 0, 320], [0, 600.0, 180], [0, 0, 1]])
    same = np.repeat([[100.0, 100.0]], 20, axis=0)              # points confondus : homographie impossible
    assert _rotation_from_matches(same, same, K) is None
    rng = np.random.default_rng(1)
    pts = rng.uniform([0, 0], [640, 360], (30, 2))
    R = _rotation_from_matches(pts, pts + [5.0, 0.0], K)        # léger panoramique
    assert R is not None and np.allclose(R @ R.T, np.eye(3), atol=1e-6)
