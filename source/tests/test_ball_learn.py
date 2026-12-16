"""Tri appris du ballon (R38) : jeu d'apprentissage auto-étiqueté par l'analyse, puis classifieur."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from tracking3d import ball_learn
from tracking3d.camera import calibrate_from_points
from tracking3d.config import Config
from tracking3d.pipeline import run
from tracking3d.synthetic import generate


def test_classifier_learns_separable_patches():
    rng = np.random.default_rng(0)
    ball = np.zeros((60, 32, 32, 3), np.uint8); ball[:] = (90, 160, 60)          # eau verte
    for p in ball:
        cv2.circle(p, (16 + rng.integers(-2, 3), 16 + rng.integers(-2, 3)), 6, (0, 220, 240), -1)
    cone = np.zeros((60, 32, 32, 3), np.uint8); cone[:] = (200, 200, 200)        # plage claire
    for p in cone:
        cv2.fillPoly(p, [np.array([[16, 6], [8, 26], [24, 26]])], (0, 220, 240))
    X = np.concatenate([ball, cone]); y = np.r_[np.ones(60), np.zeros(60)]
    F = ball_learn.features(X)
    P = ball_learn.cross_validate(F, y, np.arange(len(y)))
    assert ((P > 0.5) == (y > 0)).mean() > 0.95


def test_export_set_on_synthetic_clip(tmp_path):
    out = tmp_path / "synth"
    generate(SimpleNamespace(out=str(out), seconds=6, fps=25, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(pts["image_points"], pts["pool_points"], tuple(pts["image_size"]))
    run(out / "video.mp4", cam, tmp_path / "res", Config(), overlay=False, ocr=False, log=lambda *a: None)
    r = ball_learn.export_set(tmp_path / "res", out / "video.mp4", Config(), tmp_path / "jeu.npz", n=50, cam=cam)
    assert r["ballon"] > 10
    z = np.load(tmp_path / "jeu.npz")
    assert z["X"].shape[1:] == (32, 32, 3) and len(z["y"]) == r["vignettes"]


def test_unknown_ball_colour_uses_contrast_and_no_yellow_model(tmp_path):
    from tracking3d.colors import BALL_COLORS
    from tracking3d.detect import Detector
    from tracking3d.config import ColorRange
    out = tmp_path / "synth"
    generate(SimpleNamespace(out=str(out), seconds=2, fps=25, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(pts["image_points"], pts["pool_points"], tuple(pts["image_size"]))
    truth = json.loads((out / "verite.json").read_text())
    cfg = Config(); cfg.ball = ColorRange(BALL_COLORS["autre"])
    cap = cv2.VideoCapture(str(out / "video.mp4"))
    found = 0
    for f in range(0, 50, 5):
        cap.set(cv2.CAP_PROP_POS_FRAMES, f); ok, img = cap.read()
        _, balls = Detector(cam, cfg).detect_raw(img)
        B = np.array(truth["ball"][f])
        found += any(np.hypot(*(b.X[:2] - B[:2])) < 1.0 for b in balls if np.all(np.isfinite(b.X)))
    assert found >= 6                                   # ballon repéré sans connaître sa couleur
    assert ball_learn.choose_model(tmp_path, "rose") is None      # jamais le modèle « jaune » pour un autre ballon
    (tmp_path / "ballon_tri.npz").write_bytes(b"x")
    assert ball_learn.choose_model(tmp_path, "rose") == tmp_path / "ballon_tri.npz"


def test_review_sample_picture_and_manual_labels(tmp_path):
    from tracking3d import ball_review
    out = tmp_path / "synth"
    generate(SimpleNamespace(out=str(out), seconds=2, fps=25, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(pts["image_points"], pts["pool_points"], tuple(pts["image_size"]))
    jd = tmp_path / "job"; jd.mkdir()
    ctx = lambda job_dir, cfg, cam_=None: (ball_learn._Fixed(cam), 0.0, cfg)
    orig = ball_learn.job_context
    ball_learn.job_context = ctx
    try:
        s = ball_review.sample(jd, out / "video.mp4", Config(), n=3, seed=1)
        assert len(s) == 3 and s[0]["w"] == 960
        b = next(x for x in s if x["best"])
        jpg = ball_review.picture(jd, out / "video.mp4", Config(), b["frame"], b["best"]["u"], b["best"]["v"], b["best"]["r"])
        assert jpg[:2] == b"\xff\xd8"
        ball_review.record(jd, {"frame": b["frame"], "verdict": "bon", "candidat": b["best"]})
        ball_review.record(jd, {"frame": s[1]["frame"], "verdict": "ici", "candidat": None, "u": 400.0, "v": 300.0})
        X, y = ball_review.manual_set(jd, out / "video.mp4", Config())
        assert list(y) == [1, 1] and X.shape[1:] == (32, 32, 3)
        assert ball_review.summary([jd])["total"] == 2
    finally:
        ball_learn.job_context = orig
