"""P1-97 : Tracking 3D — changement de côté à la mi-temps pris en compte dans les zones / moitié offensive."""
import numpy as np
import pytest

pytest.importorskip("cv2")

from tracking3d.config import Config
from tracking3d.pipeline import HALFTIME_RISK_S, halftime_swap
from tracking3d.stats import player_stats


def _player(x):
    traj = np.full((20, 2), np.nan)
    traj[:, 0], traj[:, 1] = x, 10.0
    return {"traj": traj, "team": "A", "label": "P1", "team_name": "Blancs", "number": 1}


def test_side_swaps_after_halftime():
    cfg = Config()
    cfg.halftime_s = 5.0
    swapped, note = halftime_swap(cfg, f_start=0, stride=1, fps_src=2.0, n=20, start_s=0.0)
    assert swapped is not None and not swapped[:10].any() and swapped[10:].all() and "inversé" in note
    holder = np.full(20, -1)
    # joueuse A immobile près du but droit ; A défend le but gauche au début -> attaque à droite en 1re mi-temps,
    # défend ce même but droit après la mi-temps.
    st, _, _ = player_stats(0, _player(22.0), cfg, 2.0, holder, {"A": True, "B": False}, swapped)
    assert st["pct_moitie_offensive"] == pytest.approx(50.0)
    st_old, _, _ = player_stats(0, _player(22.0), cfg, 2.0, holder, {"A": True, "B": False})
    assert st_old["pct_moitie_offensive"] == pytest.approx(100.0)


def test_unknown_halftime_on_long_segment_is_said_not_guessed():
    cfg = Config()
    swapped, note = halftime_swap(cfg, 0, 30, 30.0, int(HALFTIME_RISK_S) + 10, 0.0)
    assert swapped is None and "non renseigné" in note
    swapped, note = halftime_swap(cfg, 0, 30, 30.0, 60, 0.0)
    assert swapped is None and note.startswith("constant")


def test_halftime_outside_segment():
    cfg = Config()
    cfg.halftime_s = 1000.0
    assert halftime_swap(cfg, 0, 1, 2.0, 20, 0.0)[0] is None
    cfg.halftime_s = 1.0
    sw, note = halftime_swap(cfg, 600, 1, 2.0, 20, 300.0)
    assert sw.all() and "tout le segment" in note


def test_team_possession_states_its_base():
    """P1-98 : la possession par équipe dit sur quelle part du temps analysé la porteuse est identifiée."""
    from tracking3d.stats import team_possession
    holder = np.full(100, -1)
    holder[:3], holder[3:5] = 0, 1
    players = {0: {"team_name": "Blancs"}, 1: {"team_name": "Bleus"}}
    out = team_possession(holder, players, 10.0)
    assert out["Blancs"]["pct"] == 60.0 and out["Bleus"]["pct"] == 40.0
    assert out["Blancs"]["base_pct"] == 5.0 and out["Blancs"]["temps_s"] == 0.3
