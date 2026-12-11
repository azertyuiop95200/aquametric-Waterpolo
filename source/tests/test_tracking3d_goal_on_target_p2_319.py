"""P2-319 (banc P2-305 avec ballon, chaîne ``tracking3d.pipeline.run`` complète sous panoramique) : tir qui entre
dans le but.

Avant : le point de passage au plan du but était extrapolé à l'instant ``(gx - x0) / vx0`` (vitesse horizontale
constante). Avec la traînée de l'air, un tir de 15–17 m à ~70 km/h atteint le but ~0,15 s plus tard : le point pris
était encore haut (≈ 1,4 m) et TOUS les tirs entrés dans le but du banc (3 sur 3) sortaient « non cadrés » alors que
le vol 3D était reconstruit à quelques centimètres près. Même défaut pour la détection du tir contré (P2-317)."""
import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tests import synthetic_autocalib_video as sv
from tests import synthetic_pool_video as players_mod
from tracking3d.autocalib import CameraTrack
from tracking3d.ball3d import Flight, classify_flights, goal_plane_crossing, simulate
from tracking3d.colors import CAP_COLORS
from tracking3d.config import ColorRange, Config

FPS = 10.0


def _cfg():
    cfg = Config()
    cfg.team_a.cap = ColorRange(CAP_COLORS["bleu_fonce"])
    cfg.team_b.cap = ColorRange(CAP_COLORS["blanc"])
    return cfg


def _aim(a, target, kmh=55.0):
    """Vitesse initiale qui amène EXACTEMENT le ballon (gravité + traînée du modèle) en ``target``."""
    a, target = np.asarray(a, float), np.asarray(target, float)
    nf = max(2, int(round(np.hypot(*(target[:2] - a[:2])) / (kmh / 3.6) * FPS)))
    T = nf / FPS
    v0 = (target - a) / T
    v0[2] += 0.5 * 9.81 * T
    for _ in range(30):
        v0 = v0 + (target - simulate(a, v0, [T])[0]) / T
    return v0, nf


def test_goal_plane_crossing_accounts_for_drag():
    cfg = _cfg()
    L, W = cfg.pool.length, cfg.pool.width
    a = np.array([8.0, W / 2 + 1.5, 0.45])
    target = np.array([L, W / 2 + 0.6, 0.55])
    v0, nf = _aim(a, target)
    t, P = goal_plane_crossing(a, v0, L)
    assert abs(t - nf / FPS) < 0.02
    assert np.allclose(P, target, atol=0.03)
    assert (L - a[0]) / v0[0] < t - 0.08          # l'ancienne estimation arrivait nettement trop tôt
    assert goal_plane_crossing(a, -v0, L) is None  # vol qui s'éloigne du but


def test_shot_into_the_net_is_on_target_and_misses_stay_off_target():
    cfg = _cfg()
    L, W, gh = cfg.pool.length, cfg.pool.width, cfg.pool.goal_height
    gx = L if cfg.team_a.defends_left_goal else 0.0
    sgn = 1.0 if gx > L / 2 else -1.0
    players = {0: {"team": "A", "cls": "A"}}
    cases = [((0.6, 0.55), True), ((-1.0, 0.40), True), ((1.2, 0.80), True),     # dans le but
             ((2.3, 0.55), False), ((0.3, gh + 0.45), False)]                    # à côté, au-dessus
    flights = []
    for k, ((dy, z), _) in enumerate(cases):
        a = np.array([gx - sgn * 16.5, W / 2 + 1.5, 0.45])
        v0, nf = _aim(a, (gx + sgn * 0.3, W / 2 + dy, z))
        flights.append(Flight(20 * k, 20 * k + nf, a, v0, 0.5, from_player=0, to_player=None))
    ev = classify_flights(flights, players, cfg, FPS)
    assert [e["type"] for e in ev] == ["tir"] * len(cases)
    assert [e["cadre"] for e in ev] == [c[1] for c in cases]


def _shot_video(tmp_path, who, dy, z, duration=8.0):
    cfg = _cfg()
    L, W = cfg.pool.length, cfg.pool.width
    gx = L if cfg.team_a.defends_left_goal else 0.0
    sgn = 1.0 if gx > L / 2 else -1.0
    gt = players_mod.trajectories(duration, FPS)
    hold = 20
    pos = []
    for k in range(hold):
        _, x, y = gt[who][k]
        pos.append((x + 0.25, y - 0.15, 0.45))
    a = np.array(pos[-1])
    v0, nf = _aim(a, (gx + sgn * 0.4, W / 2 + dy, z))
    pos += [(float(p[0]), float(p[1]), max(0.11, float(p[2]))) for p in simulate(a, v0, np.arange(1, nf + 1) / FPS)]
    rest = (gx + sgn * 0.5, pos[-1][1], 0.3)                        # au fond du filet
    pos += [rest] * (int(duration * FPS) - len(pos))
    video = tmp_path / f"tir_{who[1]}_{dy}.mp4"
    sv.render(video, duration_s=duration, fps=FPS, players=gt, ball=pos)
    ts = np.arange(0.0, duration + 0.01, 0.5)
    cams = [sv.camera_at(t, duration) for t in ts]
    track = CameraTrack(ts, np.array([Rot.from_matrix(c.R).as_rotvec() for c in cams]),
                        np.array([c.K[0, 0] for c in cams]), np.asarray(cams[0].center, float),
                        tuple(cams[0].image_size), {"erreur_deg": 0.1})
    return video, track, cfg


def test_full_pipeline_counts_goals_as_on_target_shots(tmp_path):
    from tracking3d.pipeline import run

    results = []
    for who, dy, z in ((("A", 3), 0.6, 0.55), (("A", 1), -1.0, 0.40), (("A", 3), 2.3, 0.55)):
        video, track, cfg = _shot_video(tmp_path, who, dy, z)
        res = run(video, track, tmp_path / f"res_{who[1]}_{dy}", cfg, overlay=False, ocr=False, log=lambda *a: None)
        shots = [e for e in res["events"] if e["type"] == "tir"]
        assert len(shots) == 1 and len(res["events"]) == 1
        results.append(shots[0]["cadre"])
    assert results == [True, True, False]      # avant : [False, False, False]


def test_full_pipeline_goalkeeper_save_is_an_on_target_shot(tmp_path):
    """Gardienne (bonnet rouge) ajoutée au banc : tir capté devant sa ligne = tir cadré « vers » la gardienne."""
    from tracking3d.pipeline import run

    cfg = _cfg()
    L, W = cfg.pool.length, cfg.pool.width
    gx = L if cfg.team_a.defends_left_goal else 0.0
    sgn = 1.0 if gx > L / 2 else -1.0
    duration = 8.0
    n = int(duration * FPS)
    gt = players_mod.trajectories(duration, FPS)
    gt[("GK", 0)] = [(i / FPS, gx - sgn * 0.9, W / 2 + 0.4) for i in range(n)]
    pos = []
    for k in range(20):
        _, x, y = gt[("A", 3)][k]
        pos.append((x + 0.25, y - 0.15, 0.45))
    a = np.array(pos[-1])
    catch = np.array([gx - sgn * 0.9 + 0.25, W / 2 + 0.25, 0.45])
    v0, nf = _aim(a, catch)
    pos += [(float(p[0]), float(p[1]), max(0.11, float(p[2]))) for p in simulate(a, v0, np.arange(1, nf + 1) / FPS)]
    pos += [tuple(catch)] * (n - len(pos))
    video = tmp_path / "arret.mp4"
    sv.render(video, duration_s=duration, fps=FPS, players=gt, ball=pos)
    ts = np.arange(0.0, duration + 0.01, 0.5)
    cams = [sv.camera_at(t, duration) for t in ts]
    track = CameraTrack(ts, np.array([Rot.from_matrix(c.R).as_rotvec() for c in cams]),
                        np.array([c.K[0, 0] for c in cams]), np.asarray(cams[0].center, float),
                        tuple(cams[0].image_size), {"erreur_deg": 0.1})
    res = run(video, track, tmp_path / "res", cfg, overlay=False, ocr=False, log=lambda *a: None)
    gks = [p["label"] for p in res["players"].values() if p.get("cls") == "GK"]
    assert len(gks) == 1
    assert len(res["events"]) == 1
    ev = res["events"][0]
    assert (ev["type"], ev["vers"], ev["cadre"], ev["contre"]) == ("tir", gks[0], True, False)
