"""P2-699 : la recherche de pose sur la ligne d'eau (``_pose_from_rope``, 1 920 ajustements par calibration
automatique) utilise des résidus vectorisés et une jacobienne groupée. Ces tests vérifient que le calcul est
IDENTIQUE à l'ancien (rotation scipy, jacobienne « 2-point » de scipy) : la vitesse ne doit rien changer au résultat."""
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot

from tracking3d.autocalib import _near_plane_normal, _pose_from_rope, _rope_residuals, _rotvec_matrices


def _reference_res(rays, P, up, w_up, near, w_near):
    def res(p):
        M = Rot.from_rotvec(p[:3]).as_matrix(); C = p[3:]
        d = (P - C) @ M.T
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        r = [(d - rays).ravel(), w_up * (M[:, 2] - up)]
        if near is not None:
            r.append(w_near * (near @ _near_plane_normal(M, C)))
        return np.concatenate(r)
    return res


def test_rotvec_matrices_match_scipy_including_zero_rotation():
    V = np.r_[Rot.random(40, random_state=3).as_rotvec(), np.zeros((1, 3)), np.full((1, 3), 1e-11)]
    assert np.abs(_rotvec_matrices(V) - Rot.from_rotvec(V).as_matrix()).max() < 1e-12


def test_batched_residuals_match_reference_with_and_without_near_edge():
    rng = np.random.default_rng(0)
    rays, P, near = rng.normal(size=(8, 3)), rng.normal(size=(8, 3)) * 10, rng.normal(size=(5, 3))
    up = np.array([0.0, 0.1, 1.0])
    X = np.c_[Rot.random(6, random_state=1).as_rotvec(), rng.normal(size=(6, 3)) * 5 + [12, -9, 7]]
    for nr in (None, near):
        ref = _reference_res(rays, P, up, 1.5, nr, 2.0)
        got = _rope_residuals(X, rays, P, up, 1.5, nr, 2.0)
        assert np.abs(got - np.array([ref(x) for x in X])).max() < 1e-12


def test_pose_from_rope_same_fit_as_scipy_numeric_jacobian():
    """Pose connue retrouvée, et même solution qu'avec la jacobienne numérique de scipy (ancien calcul)."""
    M_true = Rot.from_euler("xyz", [100, 5, -3], degrees=True).as_matrix()
    C_true = np.array([12.5, -8.0, 6.5])
    P = np.array([[x, 20.0, 0.0] for x in (0, 2, 2, 5, 20, 23, 23, 25)], float)
    rays = (P - C_true) @ M_true.T
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    up = M_true[:, 2]
    M, C, err = _pose_from_rope(rays, P, up)
    assert np.linalg.norm(C - C_true) < 1e-3 and err.max() < 1e-3
    ref = _reference_res(rays, P, up, 3.0, None, 1.0)
    x0 = np.r_[Rot.random(1, random_state=1).as_rotvec()[0], P[:, 0].mean(), -10, 6]
    from tracking3d import autocalib
    jac_calls = []
    orig = autocalib.least_squares
    def spy(fun, x0_, **kw):
        jac_calls.append(kw.get("jac"))
        return orig(fun, x0_, **kw)
    autocalib.least_squares = spy
    try:
        _pose_from_rope(rays, P, up)
    finally:
        autocalib.least_squares = orig
    assert jac_calls and all(callable(j) for j in jac_calls)
    a = least_squares(ref, x0)                      # ancien calcul : jacobienne « 2-point » de scipy
    b = least_squares(ref, x0, jac=jac_calls[0])    # jacobienne groupée réellement utilisée
    assert np.abs(a.x - b.x).max() < 1e-6 and abs(a.cost - b.cost) < 1e-9
