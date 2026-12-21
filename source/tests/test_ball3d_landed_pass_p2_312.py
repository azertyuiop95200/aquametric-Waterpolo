"""P2-312 (banc P2-305 avec ballon) : passe retombée sur l'eau puis ramassée.

``reconstruct_ball`` ajustait UN vol de la lanceuse jusqu'à la joueuse qui ramasse le ballon, en passant par les images
où il flotte immobile : trajectoire fausse de 10 à 20 m et passe « réussie » vers cette joueuse. La fin immobile est
désormais « libre » (ballon sur l'eau) et le vol s'arrête à l'arrivée, sans receveuse."""
import numpy as np

from tests import synthetic_autocalib_video as sv
from tracking3d.ball3d import reconstruct_ball, simulate
from tracking3d.config import Config

FPS = 10.0


def _scene(rest_frames):
    cfg = Config()
    cam = sv.camera_at(10.0, 20.0)
    rng = np.random.default_rng(3)
    a, b = np.array([9.0, 8.0, 0.45]), np.array([15.0, 13.0, 0.45])
    T = 1.0
    v0 = (b - a) / T
    v0[2] += 0.5 * 9.81 * T
    hold = 15
    fly = simulate(a, v0, np.arange(1, 11) / FPS)
    fly[:, 2] = np.maximum(fly[:, 2], cfg.ball_radius_m)
    rest = np.repeat([[fly[-1, 0], fly[-1, 1], cfg.ball_radius_m]], rest_frames, axis=0)
    truth = np.vstack([np.repeat([a], hold, axis=0), fly, rest, np.repeat([b], hold, axis=0)])
    n = len(truth)
    ball2d = np.c_[cam.project(truth) + rng.normal(0, 0.4, (n, 2)), np.full(n, 3.0)]
    holder = np.full(n, -1)
    holder[:hold] = 0
    holder[n - hold:] = 1
    players = {0: {"traj": np.repeat([a[:2]], n, axis=0)}, 1: {"traj": np.repeat([b[:2]], n, axis=0)}}
    return cfg, cam, truth, ball2d, holder, players, hold


def test_pass_landing_on_water_then_picked_up_is_not_a_completed_flight():
    cfg, cam, truth, ball2d, holder, players, hold = _scene(rest_frames=8)
    ball3d, state, flights = reconstruct_ball(cam, cfg, ball2d, holder, players, FPS)
    assert len(flights) == 1
    fl = flights[0]
    assert fl.from_player == 0 and fl.to_player is None
    rest = np.arange(hold + 10, hold + 18)
    assert set(state[rest[1:]]) == {"libre"}
    err_rest = np.linalg.norm(ball3d[rest[1:]] - truth[rest[1:]], axis=1)   # rest[0] : arrivée (fin du vol)
    assert err_rest.max() < 0.3
    fly = np.arange(hold, hold + 10)
    err_fly = np.linalg.norm(ball3d[fly] - truth[fly], axis=1)
    assert np.median(err_fly) < 1.0   # mesuré 0,54 (profondeur peu contrainte sans receveuse) ; avant : 1 vol faux


def test_direct_pass_keeps_its_receiver():
    cfg, cam, truth, ball2d, holder, players, hold = _scene(rest_frames=0)
    ball3d, state, flights = reconstruct_ball(cam, cfg, ball2d, holder, players, FPS)
    assert len(flights) == 1
    assert flights[0].from_player == 0 and flights[0].to_player == 1
    assert "libre" not in set(state)
