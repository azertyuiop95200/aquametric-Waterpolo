"""P2-708 : l'ajustement global de la calibration automatique (``_bundle`` / ``_bundle_refine``) utilise une
jacobienne ANALYTIQUE au lieu des différences finies groupées de scipy (ajustement ~1/3 plus rapide sur le banc
``synthetic_autocalib_video`` : 7,4 s -> 4,9 s par plage de 30 s, précision bassin inchangée). Ces tests vérifient la
jacobienne contre des différences finies centrées et que la solution reste celle des différences finies."""
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot

from tracking3d.autocalib import (_bundle_refine, _reprojection_jacobian, _rotvec_derivatives,
                                  _rotvec_matrices)


def _problem(n=6, per_pair=30, seed=0, noise=0.3):
    """Caméra qui panoramique (et zoome) : paires d'images successives et à 2 d'écart, points projetés exactement."""
    rng = np.random.default_rng(seed)
    w, h = 640, 360
    c = np.array([w / 2, h / 2])
    Rs = Rot.from_euler("xyz", np.c_[np.linspace(0, 4, n), np.linspace(0, 12, n), np.zeros(n)], degrees=True).as_matrix()
    fs = np.linspace(700, 820, n)
    obs = []
    for i in range(n):
        for j in (i + 1, i + 2):
            if j >= n:
                continue
            pa = rng.uniform([40, 40], [w - 40, h - 40], size=(per_pair, 2))
            d = np.column_stack([(pa - c) / fs[i], np.ones(per_pair)]) @ Rs[i]
            q = d @ Rs[j].T
            pb = fs[j] * q[:, :2] / q[:, 2:3] + c + rng.normal(scale=noise, size=(per_pair, 2))
            obs.append((i, j, pa, pb))
    return n, obs, (w, h), Rs, fs


def _flat(obs):
    I = np.concatenate([[o[0]] * len(o[2]) for o in obs])
    J = np.concatenate([[o[1]] * len(o[2]) for o in obs])
    return I, J, np.concatenate([o[2] for o in obs])


def test_rotvec_derivatives_match_finite_differences_including_zero():
    V = np.array([[0.0, 0.0, 0.0], [0.3, -0.2, 0.1], [1e-9, 0.0, 2e-9], [2.5, 0.4, -1.0]])
    D = _rotvec_derivatives(V, _rotvec_matrices(V))
    eps = 1e-6
    for k in range(3):
        e = np.zeros(3); e[k] = eps
        num = (_rotvec_matrices(V + e) - _rotvec_matrices(V - e)) / (2 * eps)
        assert np.abs(D[:, k] - num).max() < 1e-8


def test_reprojection_jacobian_matches_finite_differences():
    n, obs, (w, h), Rs, fs = _problem()
    I, J, PA = _flat(obs)
    c = np.array([w / 2, h / 2])
    rng = np.random.default_rng(3)
    x = np.concatenate([np.r_[Rot.from_matrix(r).as_rotvec(), np.log(f)] for r, f in zip(Rs, fs)])
    x += rng.normal(scale=0.01, size=x.shape)

    def proj(x):
        X = x.reshape(n, 4)
        R_ = _rotvec_matrices(X[:, :3]); f_ = np.exp(X[:, 3])
        da = np.column_stack([(PA - c) / f_[I, None], np.ones(len(PA))])
        q = np.einsum("nij,nj->ni", R_[J], np.einsum("nji,nj->ni", R_[I], da))
        return (f_[J, None] * q[:, :2] / q[:, 2:3] + c).ravel()

    extra = [(0, 0, 200.0), (1, 7, -30.0), (1, 3, 30.0)]
    Ja = _reprojection_jacobian(x, n, I, J, PA, c, extra).toarray()
    eps = 1e-6
    Jn = np.column_stack([(proj(x + eps * e) - proj(x - eps * e)) / (2 * eps) for e in np.eye(len(x))])
    assert Ja.shape == (2 * len(PA) + 2, 4 * n)
    assert np.abs(Ja[:2 * len(PA)] - Jn).max() < 1e-5 * np.abs(Jn).max()
    assert Ja[2 * len(PA), 0] == 200.0 and Ja[2 * len(PA) + 1, 7] == -30.0 and Ja[2 * len(PA) + 1, 3] == 30.0


def test_refine_finds_the_finite_difference_solution_and_the_true_camera():
    n, obs, size, Rs, fs = _problem(n=8, seed=1)
    # départ décalé : rotations bruitées (sauf l'image 0, fixée), focales à 90 %
    rng = np.random.default_rng(5)
    R0 = [Rs[0]] + [Rot.from_rotvec(rng.normal(scale=0.01, size=3)).as_matrix() @ r for r in Rs[1:]]
    R_, f_, err = _bundle_refine(n, obs, size, np.array(R0), fs * 0.9, max_nfev=150)
    assert np.median(err) < 0.5                       # bruit des points : 0,3 px
    assert np.abs(f_ / fs - 1).max() < 0.02
    ang = [np.degrees(np.linalg.norm(Rot.from_matrix(a @ b.T).as_rotvec())) for a, b in zip(R_, Rs)]
    assert max(ang) < 0.1                             # mesuré 0,05° (bruit 0,3 px, continuité du zoom)
    # même minimum que les différences finies groupées d'avant P2-708 (même résidus, jacobienne numérique)
    I, J, PA = _flat(obs)
    PB = np.concatenate([o[3] for o in obs])
    w, h = size
    c = np.array([w / 2, h / 2])
    x0 = np.concatenate([np.r_[Rot.from_matrix(r).as_rotvec(), np.log(f)] for r, f in zip(R0, fs * 0.9)])
    a0 = x0[:3].copy()

    def res(x):
        X = x.reshape(n, 4)
        R2 = _rotvec_matrices(X[:, :3]); f2 = np.exp(X[:, 3])
        da = np.column_stack([(PA - c) / f2[I, None], np.ones(len(PA))])
        q = np.einsum("nij,nj->ni", R2[J], np.einsum("nji,nj->ni", R2[I], da))
        p = f2[J, None] * q[:, :2] / q[:, 2:3] + c
        return np.concatenate([(p - PB).ravel(), 200 * (x[:3] - a0), 30.0 * np.diff(x[3::4])])

    s = least_squares(res, x0, loss="soft_l1", f_scale=1.5, x_scale="jac", max_nfev=150)
    f_fd = np.exp(s.x[3::4])
    assert np.abs(f_ - f_fd).max() < 0.5
