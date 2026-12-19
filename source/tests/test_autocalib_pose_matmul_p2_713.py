"""P2-713 : résidus de la recherche de pose (ligne d'eau) et pas du Levenberg-Marquardt groupé calculés par
``matmul`` au lieu d'``einsum`` : mêmes valeurs aux arrondis près, même pose retenue."""
import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d.autocalib import _batched_lm, _pose_from_rope, _rope_residuals, _rotvec_matrices


def _reference_residuals(X, rays, P, up, w_up, near, w_near):
    """Calcul d'avant P2-713 (einsum)."""
    M = _rotvec_matrices(X[:, :3]); C = X[:, 3:]
    d = np.einsum('mpj,mij->mpi', P[None] - C[:, None], M)
    d = d / np.linalg.norm(d, axis=2, keepdims=True)
    r = [(d - rays[None]).reshape(len(X), -1), w_up * (M[:, :, 2] - up[None])]
    if near is not None:
        n = np.stack([np.zeros(len(X)), C[:, 2], -C[:, 1]], axis=1)
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        r.append(w_near * np.einsum('qj,mj->mq', near, np.einsum('mij,mj->mi', M, n)))
    return np.concatenate(r, axis=1)


def _problem(seed, with_near):
    rng = np.random.default_rng(seed)
    C_true = np.array([rng.uniform(5, 20), rng.uniform(-14, -3), rng.uniform(2.5, 10)])
    M_true = Rot.from_euler("xyz", [rng.uniform(90, 115), rng.uniform(-10, 10), rng.uniform(-12, 12)],
                            degrees=True).as_matrix()
    P = np.array([[x, 20.0, 0.0] for x in np.linspace(0, 25, 10)], float)
    rays = (P - C_true) @ M_true.T
    rays += rng.normal(scale=0.004, size=rays.shape)
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    near = None
    if with_near:
        Q = np.c_[np.linspace(2, 23, 12), np.zeros(12), np.zeros(12)]
        near = (Q - C_true) @ M_true.T
        near /= np.linalg.norm(near, axis=1, keepdims=True)
    return rays, P, M_true[:, 2], near


def test_residuals_equal_previous_einsum():
    for seed in range(8):
        rays, P, up, near = _problem(seed, with_near=bool(seed % 2))
        X = np.c_[Rot.random(50, random_state=seed).as_rotvec(),
                  np.random.default_rng(seed).uniform([-5, -20, 0.2], [30, -1, 12], size=(50, 3))]
        new = _rope_residuals(X, rays, P, up, 1.0, near, 1.0)
        old = _reference_residuals(X, rays, P, up, 1.0, near, 1.0)
        assert new.shape == old.shape
        assert np.abs(new - old).max() < 1e-12


def test_same_pose_as_previous_einsum_search(monkeypatch):
    from tracking3d import autocalib
    for seed in range(6):
        rays, P, up, near = _problem(seed, with_near=bool(seed % 2))
        w_up = 1.0 if near is not None else 3.0
        new = _pose_from_rope(rays, P, up, w_up=w_up, near=near)
        monkeypatch.setattr(autocalib, "_rope_residuals", _reference_residuals)
        old = _pose_from_rope(rays, P, up, w_up=w_up, near=near)
        monkeypatch.undo()
        assert (new is None) == (old is None)
        if old is not None:
            assert np.abs(new[0] - old[0]).max() < 1e-6
            assert np.abs(new[1] - old[1]).max() < 1e-5
            assert np.abs(new[2] - old[2]).max() < 1e-5


def test_batched_lm_still_converges_every_start_family():
    rays, P, up, near = _problem(3, with_near=True)
    X0 = np.array([np.r_[rv, C0] for rv in Rot.random(20, random_state=1).as_rotvec()
                   for C0 in ([12.5, -10, 6], [12.5, -5, 4])])
    X, cost = _batched_lm(X0, lambda X_: _rope_residuals(X_, rays, P, up, 1.0, near, 1.0))
    ref = _reference_residuals(X, rays, P, up, 1.0, near, 1.0)
    assert np.allclose(cost, 0.5 * (ref * ref).sum(1), rtol=1e-10, atol=1e-15)
    assert np.nanmin(cost) < 1e-4
