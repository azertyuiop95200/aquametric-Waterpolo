"""P1-640 (passage 361) : la fenêtre de lissage des pistes suit le TEMPS (~1 s), plus un nombre fixe d'images.

Au pas 0,5 s de la page Suivi, 5 images = 2 s : virages arrondis, distances suivies sous-estimées (banc synthétique,
positions exactes : -4,5 % sur 2 min contre -0,9 % au pas 0,2 s)."""
import pytest

from analytics import spatial
from tests import synthetic_pool_video as sv


def test_window_covers_about_one_second():
    assert [spatial.smooth_window(dt) for dt in (0.1, 0.2, 0.25, 0.5, 1.0)] == [11, 5, 5, 3, 1]
    assert spatial.smooth_window(0) == 5


@pytest.mark.parametrize("step", [0.2, 0.5])
def test_exact_positions_give_the_real_distance_at_both_steps(step):
    fps = 10
    gt = sv.trajectories(120, fps)
    k = int(round(step * fps))
    tracks = {i: {"team": "A", "points": v[::k]} for i, v in enumerate(gt.values())}
    real = sum(sv.ground_truth_distance(v) for v in gt.values())
    measured = sum(p["distance_m"] for p in spatial.track_physics(tracks).values())
    assert measured == pytest.approx(real, rel=0.025)   # pas 0,5 s : -4,5 % avant (fenêtre de 2 s), -2,0 % après


def test_max_speed_is_sustained_over_one_second_not_one_noisy_step():
    """P1-641 : vitesse max = meilleure moyenne tenue sur ≥ 1 s ; un vrai sprint de 2 s à 2 m/s reste mesuré."""
    import numpy as np
    fps = 10
    gt = sv.trajectories(300, fps)
    rng = np.random.default_rng(1)
    noisy = {i: {"team": "A", "points": [(t, x + rng.normal(0, 0.1), y + rng.normal(0, 0.1)) for t, x, y in v[::2]]}
             for i, v in enumerate(gt.values())}
    vmax = max(p["vitesse_max"] for p in spatial.track_physics(noisy).values())
    assert vmax < 1.1                     # vérité 0,73 m/s ; 1,34 m/s avec le maximum d'un seul pas
    pts = [(i * 0.2, 5.0 + (0.4 * min(max(i - 10, 0), 10)), 8.0) for i in range(40)]   # 2 s à 2 m/s au milieu
    sprint = spatial.track_physics({1: {"team": "A", "points": pts}})[1]
    assert sprint["vitesse_max"] == pytest.approx(2.0, abs=0.15) and sprint["sprints"] == 1
    short = spatial.track_physics({1: {"team": "A", "points": [(0, 1, 1), (0.2, 1.2, 1), (0.4, 1.4, 1)]}}, smooth=1)[1]
    assert short["vitesse_max"] == pytest.approx(1.0, abs=0.01)   # < 1 s suivie : maximum des pas valides
