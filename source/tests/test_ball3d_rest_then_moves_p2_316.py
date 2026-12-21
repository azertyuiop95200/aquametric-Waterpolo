"""P2-316 (scénarios de tirs ajoutés au banc P2-305, chaîne ``tracking3d.pipeline.run`` sous panoramique) : ballon
arrêté sur l'eau qui n'est pas la fin du segment sans possession, et tir retombé avant le but.

Avant : (1) un ballon arrêté sur l'eau puis ramassé hors du champ (ou une seule fausse détection ensuite) faisait
ajuster TOUT le segment comme un vol : 3,5 s, 65 m, 178 km/h, erreur 70 px, et le tir devenait une « perte » ;
(2) l'image d'arrivée (ballon déjà posé) entrait dans l'ajustement : vol prolongé ~1 m au-delà du point d'arrivée
(erreur 9,5 px), et un tir retombé à 3,5 m du but devenait un tir « cadré » à 2,4 m."""
import numpy as np

from tests import synthetic_autocalib_video as sv
from tracking3d.ball3d import Flight, classify_flights, reconstruct_ball, simulate
from tracking3d.config import Config

FPS = 10.0


def _scene(after):
    cfg = Config()
    cam = sv.camera_at(10.0, 20.0)
    rng = np.random.default_rng(4)
    a, b = np.array([9.0, 8.0, 0.45]), np.array([15.0, 13.0, 0.45])
    v0 = (b - a) / 1.0
    v0[2] += 0.5 * 9.81
    hold = 15
    fly = simulate(a, v0, np.arange(1, 30) / FPS)
    k_land = int(np.argmax(fly[:, 2] < cfg.ball_radius_m))      # 1re image où le ballon a touché l'eau
    fly = fly[:k_land]
    land = np.array([fly[-1, 0] + 0.15 * (fly[-1, 0] - fly[-2, 0]), fly[-1, 1] + 0.15 * (fly[-1, 1] - fly[-2, 1]),
                     cfg.ball_radius_m])
    rest = np.repeat([land], 15, axis=0)
    gap = np.full((after, 3), np.nan)
    truth = np.vstack([np.repeat([a], hold, axis=0), fly, rest, gap, np.repeat([b], hold, axis=0)])
    n = len(truth)
    ball2d = np.c_[cam.project(np.nan_to_num(truth)) + rng.normal(0, 0.4, (n, 2)), np.full(n, 3.0)]
    ball2d[np.isnan(truth[:, 0])] = np.nan
    holder = np.full(n, -1)
    holder[:hold] = 0
    holder[n - hold:] = 1
    players = {0: {"traj": np.repeat([a[:2]], n, axis=0)}, 1: {"traj": np.repeat([b[:2]], n, axis=0)}}
    return cfg, cam, truth, ball2d, holder, players, hold, len(fly)


def test_rest_followed_by_a_stray_detection_ends_the_flight_on_the_water():
    cfg, cam, truth, ball2d, holder, players, hold, nfly = _scene(after=7)
    k_stray = hold + nfly + 15 + 3
    ball2d[k_stray, :2] = cam.project(np.array([[20.0, 4.0, 0.45]]))[0]   # une seule détection loin, ballon non vu sinon
    ball3d, state, flights = reconstruct_ball(cam, cfg, ball2d, holder, players, FPS)
    assert len(flights) == 1
    fl = flights[0]
    assert fl.f_end - fl.f_start <= nfly + 1                     # avant : tout le segment (3,5 s, 178 km/h)
    assert fl.from_player == 0 and fl.to_player is None
    v_true = np.linalg.norm(truth[hold + 1] - truth[hold]) * FPS * 3.6
    assert abs(fl.speed_kmh - v_true) / v_true < 0.15
    rest = np.arange(hold + nfly, hold + nfly + 15)
    assert set(state[rest]) == {"libre"}
    assert np.linalg.norm(ball3d[rest] - truth[rest], axis=1).max() < 0.3
    # le vol finit au dernier point EN L'AIR (pas prolongé jusqu'au ballon posé)
    assert fl.f_end == hold + nfly - 1
    assert np.linalg.norm(fl.positions(FPS)[-1] - truth[fl.f_end]) < 0.5
    assert fl.rms_px < 2.0


def test_trailing_rest_still_ends_the_flight_without_receiver():
    cfg, cam, truth, ball2d, holder, players, hold, nfly = _scene(after=0)
    ball3d, state, flights = reconstruct_ball(cam, cfg, ball2d, holder, players, FPS)
    assert len(flights) == 1 and flights[0].to_player is None and flights[0].f_end == hold + nfly - 1
    assert flights[0].extra.get("pose_sur_l_eau") is True


def test_shot_landing_on_the_water_before_the_goal_is_not_on_target():
    """Garde-fou (passe aussi sans le correctif : le défaut réel venait de l'image d'arrivée ajustée, testée plus
    haut) : un tir posé sur l'eau avant le plan du but n'est jamais « cadré »."""
    cfg = Config()
    L, W = cfg.pool.length, cfg.pool.width
    gx = L if cfg.team_a.defends_left_goal else 0.0
    toward = 1.0 if gx > L / 2 else -1.0
    players = {0: {"team": "A", "cls": "A"}}
    p0 = np.array([gx - toward * 8.0, W / 2, 0.45])
    v0 = np.array([toward * 10.0, 0.0, 3.0])
    k_end = 7                                                      # retombe ~1,5 m devant le but
    end = simulate(p0, v0, [k_end / FPS])[0]
    assert 1.0 < abs(gx - end[0]) < 2.5 and end[2] < 0.3
    fl = Flight(0, k_end, p0, v0, 0.5, 0, None)
    fl.extra["pose_sur_l_eau"] = True
    ev = classify_flights([fl], players, cfg, FPS)[0]
    assert ev["type"] == "tir" and ev["cadre"] is False
    # tir qui atteint le plan du but (capté par la gardienne / filet) : toujours cadré
    v2 = np.array([toward * 14.0, 0.0, 3.0])
    fl2 = Flight(0, 5, p0, v2, 0.5, 0, None)
    assert classify_flights([fl2], players, cfg, FPS)[0]["cadre"] is True


def test_pickup_is_kept_only_near_the_landing_point():
    """P2-315 au niveau de ``reconstruct_ball`` : la joueuse qui ramasse n'est notée qu'à ≤ 3 m du point d'arrivée."""
    cfg, cam, truth, ball2d, holder, players, hold, nfly = _scene(after=0)
    land = truth[hold + nfly, :2]
    players[1]["traj"] = np.repeat([land + [1.0, 1.5]], len(truth), axis=0)
    fl = reconstruct_ball(cam, cfg, ball2d, holder, players, FPS)[2][0]
    assert fl.extra.get("ramasse_par") == 1 and fl.extra.get("ramasse_frame") == len(truth) - hold
    players[1]["traj"] = np.repeat([land + [4.0, 3.0]], len(truth), axis=0)     # 5 m : ballon « téléporté »
    fl = reconstruct_ball(cam, cfg, ball2d, holder, players, FPS)[2][0]
    assert "ramasse_par" not in fl.extra
