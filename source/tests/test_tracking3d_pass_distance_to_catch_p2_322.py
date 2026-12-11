"""P2-322 (banc P2-305 avec ballon, chaîne ``tracking3d.pipeline.run`` complète sous panoramique, 10 i/s) : distance
et vitesse d'une passe courte à la rebondie (piste du passage 201).

Avant : (1) la distance d'une passe était mesurée entre la première et la DERNIÈRE image du vol, une image avant la
réception (à 10 i/s, jusqu'à 0,1 s de vol perdu) ; (2) la possession de la passeuse durait 2 images après le lâcher
(ballon lent rétroprojeté à hauteur de main encore à son contact) -> passe A3 -> A1 de ~4,1 m mesurée 2,8 m, à
35 km/h pour ~21 km/h réels. Maintenant : distance jusqu'au point de réception (``Flight.catch_point``), possession
coupée aux bouts quand le ballon bouge vite PAR RAPPORT à la joueuse."""
import numpy as np

from tests.test_tracking3d_goal_on_target_p2_319 import FPS, players_mod
from tests.test_tracking3d_short_bounce_pass_p2_321 import _bounce_pass_video, _cfg, _identity
from tracking3d.ball3d import Flight, _trim_moving_edges, simulate


def test_catch_point_is_one_frame_after_the_last_flight_frame():
    fl = Flight(10, 14, np.array([0.0, 0.0, 0.45]), np.array([8.0, 0.0, 2.5]), 0.5, 1, 2)
    pos = fl.positions(FPS)
    cp = fl.catch_point(FPS)
    assert len(pos) == 5
    assert np.allclose(cp, simulate(fl.p0, fl.v0, [0.5])[0])
    assert cp[0] > pos[-1, 0] + 0.5                       # 0,1 s de vol de plus à ~7 m/s


def test_trim_moving_edges_only_cuts_the_edges_where_the_ball_moves_relative_to_the_player():
    n = 20
    P = np.zeros((1, n, 2))
    P[0, :, 0] = np.arange(n) * 0.15                      # joueuse qui nage à 1,5 m/s
    Xh = np.c_[P[0, :, 0] + 0.3, np.full(n, 0.2)]         # ballon tenu : décalage constant
    Xh[17:, 1] = 0.2 + np.arange(1, 4) * 0.35             # lâché à l'image 17 : s'éloigne à 3,5 m/s
    holder = np.full(n, 7)
    out = _trim_moving_edges(holder, Xh, P, [7], FPS)
    assert (out[:17] == 7).all() and (out[17:] == -1).all()
    Xh[17:, 1] = 0.2 + np.arange(1, 4) * 0.05             # bruit / bras qui bouge lentement : rien de coupé
    assert (_trim_moving_edges(holder, Xh, P, [7], FPS) == 7).all()


def test_full_pipeline_short_bounce_pass_distance_and_speed(tmp_path):
    from tracking3d.pipeline import run

    gt = players_mod.trajectories(8.0, FPS)
    frm, to = ("A", 3), ("A", 1)
    _, x, y = gt[frm][19]
    a = np.array([x + 0.25, y - 0.15])
    _, bx, by = gt[to][30]
    b = np.array([bx + 0.25, by - 0.15])
    true_kmh = 20.9                                       # vitesse de lâcher du générateur (voir _bounce_pass_video)
    video, track, gt = _bounce_pass_video(tmp_path, frm, to)
    res = run(video, track, tmp_path / "res", _cfg(), overlay=False, ocr=False, log=lambda *a: None)
    ev = res["events"]
    assert len(ev) == 1 and ev[0]["type"] == "passe"
    ident = _identity(res["players"], gt)
    assert ident[ev[0]["de"]] == frm and ident[ev[0]["vers"]] == to
    true_dist = float(np.hypot(*(b - a)))                 # ~4,3 m (receveuse un peu plus loin que la réception)
    assert true_dist - 0.6 < ev[0]["distance_m"] <= true_dist + 0.2      # avant : 2,8 m
    assert ev[0]["frame_debut"] <= 20                                    # avant : 21 (lâcher à 19-20)
    assert ev[0]["vitesse_kmh"] < 34.0                                   # avant : 35,3 (vrai : ~21)
    assert ev[0]["vitesse_kmh"] > true_kmh - 3
