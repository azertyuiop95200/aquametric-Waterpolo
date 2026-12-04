"""R30 : revisites cherchées seulement entre images clés qui visent la même partie du décor, et centre de
caméra commun (trépied) imposé aux fenêtres de calibration."""
import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d import autocalib as ac


def _pan_sequence(n=340, f=640.0, size=(640, 360), seed=0):
    """Caméra qui balaye de gauche à droite et revient (comme en suivant le jeu), petit tangage."""
    t = np.arange(n)
    yaw = 25 * np.sin(2 * np.pi * t / 170)              # deux allers-retours
    pitch = 3 * np.sin(2 * np.pi * t / 60)
    Rs = [Rot.from_euler("yx", [y, p], degrees=True).as_matrix() for y, p in zip(yaw, pitch)]
    K = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1.0]])
    rng = np.random.default_rng(seed)
    obs = []
    for i in range(n - 1):
        uv = np.c_[rng.uniform(50, 590, 30), rng.uniform(40, 320, 30)]
        rays = np.linalg.inv(K) @ np.c_[uv, np.ones(30)].T
        Hm = K @ Rs[i + 1] @ Rs[i].T
        q = Hm @ np.linalg.inv(K) @ K @ rays
        q = (q[:2] / q[2]).T
        obs.append((i, i + 1, uv.astype(np.float32), q.astype(np.float32)))
    axes = np.array([R[2] for R in Rs])
    return obs, axes


def test_revisit_candidates_keep_true_revisits_and_prune_the_rest():
    obs, axes = _pan_sequence()
    K_idx = list(range(0, 340, 5))
    cand = ac._revisit_candidates(K_idx, obs, (640, 360))
    n_all = sum(len(K_idx) - qi - 2 for qi in range(len(K_idx)) if len(K_idx) - qi - 2 > 0)
    assert len(cand) < 0.35 * n_all
    true = [(a, b) for qi, a in enumerate(K_idx) for b in K_idx[qi + 2:]
            if np.degrees(np.arccos(np.clip(axes[a] @ axes[b], -1, 1))) < 3.0]
    kept = sum(1 for p in true if p in cand)
    # chaque image clé garde ses revisites les plus proches (8 au plus) : la grande majorité des
    # revisites quasi identiques est conservée
    assert kept >= 0.6 * len(true)
    per_key = {}
    for a, b in true:
        per_key.setdefault(a, []).append(b)
    assert all(any((a, b) in cand for b in bs) for a, bs in per_key.items())


def test_window_refit_with_common_center():
    rng = np.random.default_rng(1)
    C_true = np.array([12.5, -8.0, 5.0])
    M_true = Rot.from_euler("xyz", [-110, 2, 1], degrees=True).as_matrix()
    P = np.array([[x, 20.0, 0.0] for x in (0, 2, 2, 5, 20, 23, 23, 25)])
    d = (P - C_true) @ M_true.T
    rays = d / np.linalg.norm(d, axis=1, keepdims=True)
    up = M_true[:, 2]
    Rs = [Rot.from_euler("y", a, degrees=True).as_matrix() for a in np.linspace(-10, 10, 30)]
    C_bad = C_true + [1.5, -2.0, 0.8]             # centre faux estimé par la fenêtre seule
    tr = ac.CameraTrack(np.linspace(0, 120, 30), np.zeros((30, 3)), np.full(30, 1500.0), C_bad, (1920, 1080),
                        {"erreur_deg": 0.4})
    tr._partial = {"Rs": np.array(Rs)}
    tr._M = Rot.from_rotvec(Rot.from_matrix(M_true).as_rotvec() + rng.normal(0, 0.03, 3)).as_matrix()
    tr._rope = (rays, P, up)
    assert ac._refit_fixed_center(tr, C_true)
    assert np.allclose(tr.center, C_true)
    assert tr.quality["erreur_deg"] < 0.1 and tr.quality["centre"] == "commun au match"
    assert np.allclose(Rot.from_rotvec(tr.rotvecs[0]).as_matrix(), Rs[0] @ M_true, atol=1e-3)
    # un centre très différent n'est pas imposé à une fenêtre qu'il n'explique pas
    tr2 = ac.CameraTrack(np.linspace(0, 120, 30), np.zeros((30, 3)), np.full(30, 1500.0), C_true, (1920, 1080),
                         {"erreur_deg": 0.1})
    tr2._partial, tr2._M, tr2._rope = {"Rs": np.array(Rs)}, M_true, (rays, P, up)
    assert not ac._refit_fixed_center(tr2, C_true + [0, -12.0, 6.0])
    assert np.allclose(tr2.center, C_true)
