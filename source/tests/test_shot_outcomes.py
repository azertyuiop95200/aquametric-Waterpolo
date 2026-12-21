import numpy as np

from tracking3d.ball3d import Flight, classify_flights_context
from tracking3d.config import Config


def _players(n=60):
    tr = lambda x, y: np.tile([x, y], (n, 1)).astype(float)
    return {0: {"team": "A", "cls": "A", "traj": tr(16.0, 10.0)},
            1: {"team": "B", "cls": "GK", "traj": tr(24.5, 10.0)},
            2: {"team": "B", "cls": "B", "traj": tr(19.0, 10.0)}}


def _flight(p0, v0, f_end, to=None, f0=0, frm=0):
    return Flight(f0, f_end, np.array(p0, float), np.array(v0, float), 1.0, from_player=frm, to_player=to)


def test_shot_outcomes():
    cfg = Config()
    cfg.team_a.defends_left_goal = True          # A attaque le but de droite (x = L)
    L, W = cfg.pool.length, cfg.pool.width
    pl = _players()
    fps = 10
    goal = _flight([16, W / 2, 1.0], [14, 0, 3.0], 9)                     # rentre dans le but
    saved = _flight([16, W / 2, 1.0], [14, 0, 1.0], 5, to=1)             # capté par la gardienne adverse
    wide = _flight([16, W / 2, 1.0], [14, 6, 3.0], 9)                     # à côté
    block = _flight([16, W / 2, 1.0], [14, 0, 0.5], 1, f0=0)               # stoppé à 2,7 m par une défenseuse…
    block.f_start, block.f_end = 30, 32
    rebound = _flight([18.7, W / 2, 0.5], [-8, 1, 0.5], 37, f0=33, frm=2)  # … qui le renvoie (rebond)
    ev = classify_flights_context([goal, saved, wide, block, rebound], pl, cfg, fps)
    assert len(ev) == 4                                                    # le rebond n'est pas une action à part
    issues = [e["issue"] for e in ev]
    assert issues[1] == "arrêt"
    assert issues[3] == "contré" and ev[3]["contre_par"] == 2
    assert issues[0] == "but" and issues[2] == "hors cadre"
