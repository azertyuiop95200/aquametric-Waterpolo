"""P1-216 : Tracking 3D — un sprint est un effort au-dessus de 2 m/s tenu au moins 1 s, pas chaque image au-dessus."""
import numpy as np
import pytest

pytest.importorskip("cv2")

from tracking3d.config import Config
from tracking3d.stats import count_sprints, player_stats

FPS = 25.0


def _player(xs):
    traj = np.zeros((len(xs), 2))
    traj[:, 0], traj[:, 1] = xs, 10.0
    return {"traj": traj, "team": "A", "label": "P1", "team_name": "Blancs", "number": 1}


def _traj_from_speeds(speeds):
    x = np.concatenate([[2.0], 2.0 + np.cumsum(np.asarray(speeds) / FPS)])
    return x


def test_speed_oscillating_around_threshold_is_one_sprint():
    # 4 s à 1,95 / 2,05 m/s en alternance image par image : un seul effort soutenu, pas 50 sprints.
    speeds = [1.95, 2.05] * 50
    st, _, _ = player_stats(0, _player(_traj_from_speeds(speeds)), Config(), FPS, np.full(101, -1), {"A": True, "B": False})
    assert st["nb_sprints_>2ms"] == 1


def test_short_spikes_are_not_sprints():
    v = np.full(200, 1.0)
    for f in (20, 60, 100, 140):          # pics isolés de 0,2 s (bruit de suivi)
        v[f:f + 5] = 2.6
    assert count_sprints(v, FPS) == 0


def test_two_separate_efforts_count_twice():
    v = np.full(300, 1.0)
    v[20:60] = 2.4                        # 1,6 s
    v[150:190] = 2.4                      # 1,6 s, séparé de 3,6 s
    assert count_sprints(v, FPS) == 2


def test_effort_from_first_frame_and_nan_gap_bridged():
    v = np.full(100, 1.0)
    v[:30] = 2.5                          # sprint dès la première image (avant : jamais compté)
    v[10:13] = np.nan                     # image non suivie au milieu du sprint
    assert count_sprints(v, FPS) == 1
