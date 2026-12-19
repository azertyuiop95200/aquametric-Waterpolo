"""P2-711 : les ajustements de la calibration automatique (``_bundle`` / ``_bundle_refine``) résolvent chaque pas
EXACTEMENT sur les équations normales (``_robust_lm``, ~300 paramètres) au lieu de ``least_squares`` trf, dont les pas
passaient par ``lsmr`` (~230 produits matrice-vecteur par pas, ~4 s par plage de 30 s). Ces tests vérifient : même
minimum que ``least_squares`` (perte soft_l1, bornes), bornes respectées, caméra vraie retrouvée, plus de lsmr."""
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot

from tracking3d import autocalib as ac
from tests.test_autocalib_analytic_jacobian_p2_708 import _problem


def _angles(Ra, Rb):
    rel = lambda R: [r @ R[0].T for r in R]
    return [np.degrees(np.linalg.norm(Rot.from_matrix(a @ b.T).as_rotvec())) for a, b in zip(rel(Ra), rel(Rb))]


def _robust_problem(seed=0, outliers=0.1):
    """Ajustement non linéaire avec valeurs aberrantes (où la perte soft_l1 compte) et une borne active."""
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 4, 200)
    true = np.array([2.0, -0.7, 0.5])
    y = true[0] * np.exp(true[1] * t) + true[2] + rng.normal(scale=0.02, size=t.size)
    bad = rng.random(t.size) < outliers
    y[bad] += rng.normal(scale=2.0, size=bad.sum())
    res = lambda x: (x[0] * np.exp(x[1] * t) + x[2] - y) / 0.05
    jac = lambda x: np.column_stack([np.exp(x[1] * t), x[0] * t * np.exp(x[1] * t), np.ones_like(t)]) / 0.05
    return res, jac, true


def test_same_minimum_as_scipy_soft_l1():
    for seed in range(4):
        res, jac, true = _robust_problem(seed)
        lb, ub = np.full(3, -np.inf), np.full(3, np.inf)
        x0 = np.array([1.0, -0.2, 0.0])
        ref = least_squares(res, x0, jac=jac, loss="soft_l1", f_scale=1.5, x_scale="jac")
        x, nfev = ac._robust_lm(res, jac, x0, lb, ub, f_scale=1.5, max_nfev=200)
        assert nfev <= 200
        assert np.abs(x - ref.x).max() < 1e-5, (x, ref.x)
        assert np.abs(x - true).max() < 0.05


def test_bounds_are_respected():
    res, jac, _ = _robust_problem(1)
    lb, ub = np.array([-np.inf, -np.inf, -np.inf]), np.array([np.inf, np.inf, 0.3])   # vrai décalage 0,5 > 0,3
    x0 = np.array([1.0, -0.2, 0.0])
    ref = least_squares(res, x0, jac=jac, bounds=(lb, ub), loss="soft_l1", f_scale=1.5, x_scale="jac")
    x, _ = ac._robust_lm(res, jac, x0, lb, ub, f_scale=1.5, max_nfev=200)
    assert np.all(x <= ub) and abs(x[2] - 0.3) < 1e-9
    assert np.abs(x - ref.x).max() < 1e-5, (x, ref.x)


def test_bundle_recovers_the_true_camera_without_lsmr(monkeypatch):
    called = []
    monkeypatch.setattr(ac, "least_squares", lambda *a, **k: called.append(1))
    n, obs, size, Rs, fs = _problem(n=12, per_pair=40, seed=2, noise=0.5)
    seq = [o for o in obs if o[1] - o[0] <= 3]
    R1, f1, _ = ac._bundle(n, seq, size, 0.8 * size[0], None, max_nfev=150, ftol=ac.BUNDLE_INIT_FTOL)
    R2, f2, e2 = ac._bundle_refine(n, obs, size, R1, f1, max_nfev=150)
    assert not called
    assert np.abs(f2 / fs - 1).max() < 0.01
    assert max(_angles(R2, Rs)) < 0.05
    assert np.median(e2) < 1.0       # bruit des points 0,5 px


def test_bundle_same_camera_as_previous_scipy_fit():
    """Ancien calcul (``least_squares`` trf + lsmr) reproduit via la même jacobienne : coût au moins aussi bas (l'ancien
    s'arrêtait à ``max_nfev`` = 150 sans converger : coût 157,94 contre 157,78) et caméra aussi juste."""
    n, obs, size, Rs, fs = _problem(n=10, per_pair=40, seed=4, noise=0.5)
    orig = ac._robust_lm

    def scipy_fit(res, jac, x0, lb, ub, f_scale=1.5, max_nfev=200, ftol=1e-8, **k):
        s = least_squares(res, x0, jac=jac, bounds=(lb, ub), loss="soft_l1", f_scale=f_scale,
                          x_scale="jac", max_nfev=max_nfev, ftol=ftol)
        return s.x, s.nfev

    costs = {}

    def cost_of(name, fit):
        def wrapped(res, jac, x0, lb, ub, f_scale=1.5, max_nfev=200, ftol=1e-8, **k):
            x, nfev = fit(res, jac, x0, lb, ub, f_scale, max_nfev, ftol)
            z = (res(x) / f_scale) ** 2
            costs[name] = f_scale ** 2 * np.sum(np.sqrt(1 + z) - 1)
            return x, nfev
        return wrapped

    try:
        ac._robust_lm = cost_of("scipy", scipy_fit)
        R0, f0, _ = ac._bundle(n, obs, size, 0.8 * size[0], None, max_nfev=150)
        ac._robust_lm = cost_of("exact", orig)
        R1, f1, _ = ac._bundle(n, obs, size, 0.8 * size[0], None, max_nfev=150)
    finally:
        ac._robust_lm = orig
    assert costs["exact"] <= costs["scipy"] * (1 + 1e-6), costs
    assert np.abs(f1 / f0 - 1).max() < 5e-3            # mesuré 2,6e-3 (même ordre que l'écart à la vérité)
    # aussi juste que l'ancien face à la vérité (mesuré : 0,0021 / 0,052° contre 0,0020 / 0,053°)
    assert np.abs(f1 / fs - 1).max() < 3e-3
    assert max(_angles(R1, R0)) < 0.05                 # mesuré 0,030°
    assert max(_angles(R1, Rs)) <= max(_angles(R0, Rs)) + 0.01
