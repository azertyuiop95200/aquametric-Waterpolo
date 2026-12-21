"""P2-180 : cartes de chaleur dans l'orientation de la 1re mi-temps quand le segment contient la mi-temps."""
import numpy as np

from tracking3d.config import Config
from tracking3d.stats import heatmap


def test_goalkeeper_heatmap_stays_at_one_goal_after_halftime():
    cfg = Config()
    L, W = cfg.pool.length, cfg.pool.width
    n = 100
    traj = np.array([[1.0, W / 2]] * 50 + [[L - 1.0, W / 2]] * 50)    # a changé de but à la mi-temps
    present = np.ones(n, bool)
    swapped = np.arange(n) >= 50
    H = heatmap(traj, present, cfg, swapped=swapped)
    assert H[:, :2].sum() == n and H[:, -2:].sum() == 0
    H0 = heatmap(traj, present, cfg)                                 # sans l'instant : les deux buts
    assert H0[:, :2].sum() == 50 and H0[:, -2:].sum() == 50


def test_lateral_side_also_turned():
    cfg = Config()
    L, W = cfg.pool.length, cfg.pool.width
    traj = np.array([[10.0, 2.0], [L - 10.0, W - 2.0]])
    H = heatmap(traj, np.ones(2, bool), cfg, swapped=np.array([False, True]))
    assert H[2, 10] == 2
