"""P2-709 : l'ajustement INITIAL de la calibration automatique (``_bundle``, premier bloc) s'arrête quand le coût ne
baisse plus que de 1e-5 en relatif (``BUNDLE_INIT_FTOL``) au lieu d'aller jusqu'à ``max_nfev`` (150) : la fin ne
gagnait que ~0,01 % du coût et l'ajustement global ``_bundle_refine`` qui suit converge de toute façon.
Ces tests vérifient le gain d'évaluations et que la caméra finale (après ``_bundle_refine``) est la même."""
import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d import autocalib as ac
from tests.test_autocalib_analytic_jacobian_p2_708 import _problem


def _count_nfev(monkeypatch):
    """P2-711 : les ajustements passent par ``_robust_lm`` (plus par ``least_squares``) : même comptage."""
    calls = []
    orig = ac._robust_lm

    def counting(res, jac, x0, lb, ub, f_scale=1.5, max_nfev=200, ftol=1e-8, **k):
        x, nfev = orig(res, jac, x0, lb, ub, f_scale, max_nfev, ftol, **k)
        calls.append((ftol, nfev))
        return x, nfev

    monkeypatch.setattr(ac, "_robust_lm", counting)
    return calls


def _angles(Ra, Rb):
    """Écarts angulaires des rotations RELATIVES à l'image 0 (l'orientation d'ensemble est fixée ensuite par la
    verticale et la ligne d'eau : seule la forme du panoramique compte ici)."""
    rel = lambda R: [r @ R[0].T for r in R]
    return [np.degrees(np.linalg.norm(Rot.from_matrix(a @ b.T).as_rotvec())) for a, b in zip(rel(Ra), rel(Rb))]


def test_initial_bundle_stops_earlier_and_refine_reaches_the_same_camera(monkeypatch):
    n, obs, size, Rs, fs = _problem(n=12, per_pair=40, seed=2, noise=0.5)
    seq = [o for o in obs if o[1] - o[0] <= 3]
    calls = _count_nfev(monkeypatch)
    out = {}
    for ftol in (1e-8, ac.BUNDLE_INIT_FTOL):
        R1, f1, e1 = ac._bundle(n, seq, size, 0.8 * size[0], None, max_nfev=150, ftol=ftol)
        R2, f2, e2 = ac._bundle_refine(n, obs, size, R1, f1, max_nfev=150)
        out[ftol] = (R2, f2, e2)
    nfev_strict, nfev_fast = calls[0][1], calls[2][1]
    assert calls[0][0] == 1e-8 and calls[2][0] == ac.BUNDLE_INIT_FTOL
    assert nfev_fast < nfev_strict, (nfev_fast, nfev_strict)
    (Ra, fa, ea), (Rb, fb, eb) = out[1e-8], out[ac.BUNDLE_INIT_FTOL]
    assert np.abs(fb / fa - 1).max() < 2e-3             # mesuré 3e-4
    assert max(_angles(Ra, Rb)) < 0.02                 # mesuré 0,004°
    assert abs(np.median(ea) - np.median(eb)) < 0.02
    # et toujours la vraie caméra (bruit des points 0,5 px)
    assert np.abs(fb / fs - 1).max() < 0.02
    assert max(_angles(Rb, Rs)) < 0.1                  # mesuré 0,022° (0,022° avant)


def test_auto_calibrate_uses_the_initial_tolerance_only_for_the_first_bundle():
    import inspect
    src = inspect.getsource(ac.auto_calibrate)
    assert "ftol=BUNDLE_INIT_FTOL" in src
    # _bundle_refine garde la tolérance par défaut (précision finale)
    assert "ftol" not in inspect.getsource(ac._bundle_refine)
    assert ac.BUNDLE_INIT_FTOL == 1e-5
