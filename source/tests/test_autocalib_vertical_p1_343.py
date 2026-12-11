"""P1-343 : verticale du monde de la calibration automatique pondérée par la longueur des segments.

Sur un décor chargé, beaucoup de segments courts et un peu obliques s'accordent avec une verticale penchée de quelques
dixièmes de degré : le RANSAC par comptage la préférait. La ligne d'eau du bord opposé étant une droite, la pose de la
caméra hérite de cette erreur (banc P2-305 : 0,3° de roulis -> ~0,7 m en x, côté caméra jusqu'à 0,47 m ; après : 0,16 m).
"""
import numpy as np

from tracking3d.autocalib import _ransac_plane_normal, _vertical_up


def _normals(up, n, noise, rng):
    """Normales de segments verticaux vus depuis une caméra (azimuts ±40°) pour une verticale ``up`` donnée."""
    az = np.radians(rng.uniform(-40, 40, n))
    view = np.column_stack([np.sin(az), np.cos(az), rng.uniform(-0.4, 0.1, n)])
    nv = np.cross(np.broadcast_to(up, view.shape), view) + rng.normal(0, noise, (n, 3))
    return nv / np.linalg.norm(nv, axis=1, keepdims=True)


def _angle_deg(a, b):
    return float(np.degrees(np.arccos(min(1.0, abs(a @ b)))))


def test_long_true_verticals_beat_many_short_slanted_segments():
    rng = np.random.default_rng(3)
    up = np.array([0.0, 0.0, 1.0])
    tilted = np.array([np.sin(np.radians(0.3)), 0.0, np.cos(np.radians(0.3))])
    true_v = _normals(up, 400, 0.0008, rng)          # vrais verticaux : longs (40 px)
    clutter = _normals(tilted, 600, 0.0008, rng)     # bruit de décor : courts (8 px), cohérents avec une verticale penchée
    normals = np.vstack([true_v, clutter])
    lengths = np.r_[np.full(400, 40.0), np.full(600, 8.0)]

    counted, _ = _ransac_plane_normal(normals, 0.004, np.random.default_rng(0))
    assert _angle_deg(counted, tilted) < _angle_deg(counted, up)     # le comptage seul se trompe de verticale

    found, inl = _vertical_up(normals, lengths, 0.004, np.random.default_rng(0))
    assert _angle_deg(found, up) < 0.05
    assert inl[:400].mean() > 0.9
