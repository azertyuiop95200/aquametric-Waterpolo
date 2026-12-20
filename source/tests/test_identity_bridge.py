"""R110 : recollage des chaînes d'une joueuse sortie du champ de la caméra puis revenue (par élimination)."""
import numpy as np

from tracking3d.identity import bridge_chains


def _player(n, team, seg, xy, uv):
    traj = np.full((n, 2), np.nan)
    pix = np.full((n, 3), np.nan)
    traj[seg] = xy
    pix[seg, 0], pix[seg, 1], pix[seg, 2] = uv[0], uv[1], 20
    return {"traj": traj, "pix": pix, "team": team, "cls": team}


def _setup(read_b=None):
    fps, n = 5, 400
    s1, s2, s3 = np.arange(0, 50), np.arange(150, 200), np.arange(0, 200)
    players = {
        1: _player(n, "A", s1, (20.0, 10.0), (1900, 500)),      # sort à droite de l'image à 10 s
        2: _player(n, "A", s2, (22.0, 11.0), (1890, 520)),      # revient à droite à 30 s
        3: _player(n, "B", s3, (12.0, 8.0), (900, 500)),        # adversaire, toujours visible (largeur ≈ 1900)
    }
    pieces = [{"id": 0, "pid": 1, "team": "A", "gk": False, "idx": s1, "xy": players[1]["traj"][s1]},
              {"id": 1, "pid": 2, "team": "A", "gk": False, "idx": s2, "xy": players[2]["traj"][s2]},
              {"id": 2, "pid": 3, "team": "B", "gk": False, "idx": s3, "xy": players[3]["traj"][s3]}]
    ev = {0: {7: 3.0}, 1: dict(read_b or {})}
    votes = lambda ch: {k: w for p in ch for k, w in ev.get(p, {}).items()}
    return [[0], [1], [2]], {pc["id"]: pc for pc in pieces}, players, fps, votes


def test_player_leaving_view_is_the_one_coming_back():
    final, pc_by, players, fps, votes = _setup()
    merged, n = bridge_chains(final, pc_by, players, fps, votes)
    assert n == 1 and [0, 1] in merged and [2] in merged


def test_two_different_sure_numbers_are_not_joined():
    final, pc_by, players, fps, votes = _setup(read_b={9: 3.0})
    merged, n = bridge_chains(final, pc_by, players, fps, votes)
    assert n == 0 and len(merged) == 3
