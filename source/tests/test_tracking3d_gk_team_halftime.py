"""P1-196 : équipe des gardiennes après la mi-temps.

Les deux gardiennes portent la même couleur de bonnet : leur équipe se déduit du but gardé. Avant, ce côté était
pris tel quel sur tout le segment → une gardienne suivie seulement en 2e mi-temps (après le changement de but)
était attribuée à l'équipe adverse, même avec l'instant de mi-temps renseigné."""
import numpy as np
import pytest

pytest.importorskip("cv2")

from tracking3d.config import Config
from tracking3d.pipeline import _build_players
from tracking3d.track import Track

N, HT = 200, 100


def _gk_track(tid, x, frames):
    return [Track(id=tid, cls="GK", kf=None, start=frames[0],
                  frames=[(f, x, 10.0, 0, 0, 5, True) for f in frames])]


def _teams(swapped):
    cfg = Config()
    L = cfg.pool.length
    left_first = _gk_track(1, 1.0, list(range(0, HT)))             # gardienne du but gauche, 1re mi-temps
    right_first = _gk_track(2, L - 1.0, list(range(0, HT)))        # gardienne du but droit, 1re mi-temps
    # 2e mi-temps : les équipes ont changé de but
    a_second = _gk_track(3, L - 1.0, list(range(HT, N)))           # même équipe que left_first
    b_second = _gk_track(4, 1.0, list(range(HT, N)))
    players = _build_players([left_first, right_first, a_second, b_second], cfg, 25.0, N, None, swapped)
    by_track = {p["track_ids"][0]: p["team"] for p in players.values()}
    return cfg, by_track


def test_goalkeeper_team_kept_after_halftime():
    swapped = np.arange(N) >= HT
    cfg, t = _teams(swapped)
    assert t[1] == t[3] and t[2] == t[4] and t[1] != t[2]
    team_left = "A" if cfg.team_a.defends_left_goal else "B"
    assert t[1] == team_left


def test_without_halftime_side_is_used_as_is():
    _, t = _teams(None)
    assert t[1] == t[4] and t[2] == t[3]           # comportement inchangé quand l'instant est inconnu
