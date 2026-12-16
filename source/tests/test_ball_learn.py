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
