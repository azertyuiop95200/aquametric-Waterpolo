"""P2-714 : recherche de pose sur la ligne d'eau — les départs dont la caméra part « à l'infini » (centre à plus de
``POSE_MAX_CAMERA_DIST_M`` du bassin) sont abandonnés au lieu de tourner jusqu'à ``max_iter`` : même pose retenue,
moins d'itérations."""
import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d import autocalib
from tracking3d.autocalib import POSE_MAX_CAMERA_DIST_M, _batched_lm, _pose_from_rope, _rope_residuals
from tests.test_autocalib_pose_matmul_p2_713 import _problem


def _starts(P):
    return np.array([np.r_[rv, C0] for rv in Rot.random(60, random_state=1).as_rotvec()
                     for C0 in ([P[:, 0].mean(), -10, 6], [P[:, 0].mean(), -5, 4])])


def test_far_starts_are_dropped_and_never_kept():
    rays, P, up, near = _problem(0, with_near=False)
    f = lambda X_: _rope_residuals(X_, rays, P, up, 3.0, near, 1.0)
    X_ref, c_ref = _batched_lm(_starts(P), f)
    far_ref = np.linalg.norm(X_ref[:, 3:] - P.mean(0), axis=1) > POSE_MAX_CAMERA_DIST_M
    assert far_ref.any()                         # le problème contient bien des départs qui dérivent
    X, c = _batched_lm(_starts(P), f,
                       out_of_range=lambda X_: np.linalg.norm(X_[:, 3:] - P.mean(0), axis=1) > POSE_MAX_CAMERA_DIST_M)
    far = np.linalg.norm(X[:, 3:] - P.mean(0), axis=1) > POSE_MAX_CAMERA_DIST_M
    assert np.all(np.isinf(c[far])) and far.sum() >= far_ref.sum()
    assert np.isclose(np.nanmin(c), np.nanmin(c_ref), rtol=1e-6, atol=1e-12)


def test_same_pose_as_without_dropping(monkeypatch):
    for seed in range(12):
        rays, P, up, near = _problem(seed, with_near=bool(seed % 2))
        w_up = 1.0 if near is not None else 3.0
        new = _pose_from_rope(rays, P, up, w_up=w_up, near=near)
        monkeypatch.setattr(autocalib, "POSE_MAX_CAMERA_DIST_M", np.inf)
        old = _pose_from_rope(rays, P, up, w_up=w_up, near=near)
        monkeypatch.undo()
        assert (new is None) == (old is None)
        if old is not None:
            assert np.abs(new[0] - old[0]).max() < 1e-6
            assert np.abs(new[1] - old[1]).max() < 1e-5
            assert np.abs(new[2] - old[2]).max() < 1e-5


def test_fewer_residual_calls(monkeypatch):
    calls = {"n": 0}
    real = autocalib._rope_residuals

    def counting(*a, **k):
        calls["n"] += 1
        return real(*a, **k)

    monkeypatch.setattr(autocalib, "_rope_residuals", counting)
    rays, P, up, near = _problem(0, with_near=False)
    _pose_from_rope(rays, P, up)
    new = calls["n"]
    calls["n"] = 0
    monkeypatch.setattr(autocalib, "POSE_MAX_CAMERA_DIST_M", np.inf)
    _pose_from_rope(rays, P, up)
    assert new < 0.7 * calls["n"]
