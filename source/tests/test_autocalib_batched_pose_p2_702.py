"""P2-702 : la recherche de pose sur la ligne d'eau ajuste ses 120 départs ENSEMBLE (Levenberg-Marquardt groupé),
puis reprend les meilleurs minima par ``least_squares``. Ces tests comparent au calcul précédent (120
``least_squares`` successifs) : même pose retenue, même décision (caméra gardée ou rejetée)."""
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot

from tracking3d import autocalib
from tracking3d.autocalib import _batched_lm, _pose_from_rope, _rope_residuals


def _old_pose_from_rope(rays, P, up, w_up=3.0, near=None, w_near=1.0):
    """Calcul d'avant P2-702 (120 départs, un ``least_squares`` chacun)."""
    def res(p):
        return _rope_residuals(p[None], rays, P, up, w_up, near, w_near)[0]
    best = None
    for rv in Rot.random(60, random_state=1).as_rotvec():
        for C0 in ([P[:, 0].mean(), -10, 6], [P[:, 0].mean(), -5, 4]):
            s = least_squares(res, np.r_[rv, C0])
            if s.x[5] <= 0.5:
                continue
            if best is None or s.cost < best.cost:
                best = s
    if best is None:
        return None
    M = Rot.from_rotvec(best.x[:3]).as_matrix(); C = best.x[3:]
    d = (P - C) @ M.T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return M, C, np.degrees(np.arccos(np.clip((d * rays).sum(1), -1, 1)))


def _problem(C_true, euler, length=25.0, width=20.0, noise=0.0, seed=0, with_near=False):
    rng = np.random.default_rng(seed)
    M_true = Rot.from_euler("xyz", euler, degrees=True).as_matrix()
    P = np.array([[x, width, 0.0] for x in (0, 2, 2, 5, length - 5, length - 2, length - 2, length)], float)
    rays = (P - C_true) @ M_true.T
    rays += rng.normal(scale=noise, size=rays.shape)
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    near = None
    if with_near:
        Q = np.c_[np.linspace(2, length - 2, 12), np.zeros(12), np.zeros(12)]
        near = (Q - C_true) @ M_true.T
        near /= np.linalg.norm(near, axis=1, keepdims=True)
    return rays, P, M_true[:, 2], near


def _kept(r, width=20.0):
    return r is not None and r[1][1] < width and 1.0 < r[1][2] < 40


def test_batched_lm_reaches_scipy_minimum():
    rays, P, up, _ = _problem(np.array([12.5, -8.0, 6.5]), [100, 5, -3], noise=0.004, seed=2)
    f = lambda X: _rope_residuals(X, rays, P, up, 3.0, None, 1.0)
    X0 = np.r_[Rot.random(1, random_state=4).as_rotvec()[0], 12.5, -10, 6][None]
    X, cost = _batched_lm(X0, f)
    s = least_squares(lambda p: f(p[None])[0], X0[0])
    assert abs(cost[0] - s.cost) < 1e-9 and np.abs(X[0, 3:] - s.x[3:]).max() < 1e-4


def test_same_pose_and_decision_as_previous_search():
    cases = [
        _problem(np.array([12.5, -8.0, 6.5]), [100, 5, -3], noise=0.003, seed=1),
        _problem(np.array([15.0, -3.0, 3.2]), [95, -8, 10], length=30.0, noise=0.005, seed=3, with_near=True),
        _problem(np.array([9.0, -12.0, 9.0]), [110, 0, -12], noise=0.008, seed=5),
    ]
    for rays, P, up, near in cases:
        w_up = 3.0 if near is None else 1.0
        old = _old_pose_from_rope(rays, P, up, w_up=w_up, near=near)
        new = _pose_from_rope(rays, P, up, w_up=w_up, near=near)
        assert _kept(old) == _kept(new)
        if _kept(old):
            assert np.abs(new[1] - old[1]).max() < 1e-3
            assert np.abs(new[0] - old[0]).max() < 1e-4
            assert np.abs(new[2] - old[2]).max() < 1e-3


def test_far_fewer_least_squares_calls():
    rays, P, up, _ = _problem(np.array([12.5, -8.0, 6.5]), [100, 5, -3], noise=0.003, seed=1)
    calls = []
    orig = autocalib.least_squares
    def spy(*a, **kw):
        calls.append(1)
        return orig(*a, **kw)
    autocalib.least_squares = spy
    try:
        r = _pose_from_rope(rays, P, up)
    finally:
        autocalib.least_squares = orig
    assert r is not None and len(calls) <= autocalib.POSE_POLISH_CANDIDATES < 120
