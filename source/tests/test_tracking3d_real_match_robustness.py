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


def test_one_pass_color_segmentation_matches_inrange():
    import cv2
    from tracking3d.config import ColorRange
    from tracking3d.detect import ColorSegmenter, color_mask
    from tracking3d.colors import BALL_COLORS, CAP_COLORS
    rng = np.random.default_rng(3)
    hsv = np.dstack([rng.integers(0, 180, (120, 160)), rng.integers(0, 256, (120, 160)),
                     rng.integers(0, 256, (120, 160))]).astype(np.uint8)
    cols = {k: ColorRange(v) for k, v in CAP_COLORS.items()}
    cols.update({"rose": ColorRange(BALL_COLORS["rose"]), "gk": Config().goalkeeper_cap})
    masks = ColorSegmenter(cols).masks(hsv)          # 12 plages : deux paquets de 8 bits
    for k, cr in cols.items():
        assert np.array_equal(masks[k] > 0, color_mask(hsv, cr) > 0), k
    assert cv2.countNonZero(masks["blanc"]) > 0


def test_long_period_without_possession_is_not_fitted_as_one_flight():
    """Vrai match : des minutes sans possession détectée faisaient ajuster un « vol » de plusieurs minutes."""
    import time
    from tracking3d.ball3d import reconstruct_ball
    cfg = Config()
    cam = look_at([12.5, -9.0, 4.6], [12.5, 10.0, 0.0], 1500, (1920, 1080))
    fps, n = 30.0, 30 * 120                       # 2 minutes sans possession
    rng = np.random.default_rng(0)
    t = np.arange(n) / fps
    X = np.c_[12.5 + 8 * np.sin(t / 7), 10 + 6 * np.cos(t / 5), np.full(n, cfg.ball_radius_m)]
    uv = cam.project(X) + rng.normal(0, 1.0, (n, 2))
    ball2d = np.c_[uv, np.full(n, 6.0)]
    ball2d[rng.random(n) < 0.3] = np.nan          # ballon souvent perdu de vue
    holder = np.full(n, -1)
    t0 = time.time()
    ball3d, state, flights = reconstruct_ball(cam, cfg, ball2d, holder, {}, fps)
    assert time.time() - t0 < 20
    assert all((f.f_end - f.f_start) / fps <= cfg.max_flight_s + 0.1 for f in flights)
