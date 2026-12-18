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
