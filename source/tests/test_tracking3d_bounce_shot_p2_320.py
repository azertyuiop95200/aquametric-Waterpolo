"""P2-320 (banc P2-305 avec ballon, chaîne ``tracking3d.pipeline.run`` complète sous panoramique) : tir « à la
rebondie » (le ballon rebondit sur l'eau 2 à 3 m devant le but avant d'entrer).

Avant : un seul arc balistique était ajusté à travers le rebond — erreur 6 à 12 px, vitesse surestimée
(≈ 82 km/h au lieu de 79) et passage au plan du but extrapolé SOUS l'eau : 3 tirs à la rebondie dans le but sur 3
comptés « non cadrés ». Le modèle avec un rebond (restitution verticale + part de vitesse horizontale gardée) n'est
retenu que s'il divise l'erreur au moins par 2, avec un impact franc entre deux observations."""
import numpy as np

from tests.test_tracking3d_goal_on_target_p2_319 import FPS, CameraTrack, Rot, _aim, _cfg, players_mod, sv
from tracking3d.ball3d import Flight, classify_flights, simulate, simulate_bounce


def _bounce_path(a, bounce_pt, gx, sgn, e=0.55, keep=0.8):
    v0, nf = _aim(a, bounce_pt, kmh=65)
    pre = [tuple(map(float, p)) for p in simulate(a, v0, np.arange(1, nf + 1) / FPS)]
    T = nf / FPS
    q = simulate(a, v0, [T - 0.005, T])
    v = (q[1] - q[0]) / 0.005
    vb = np.array([v[0] * keep, v[1] * keep, -v[2] * e])
    post = []
    for p in simulate(bounce_pt, vb, np.arange(1, 40) / FPS):
        if sgn * (p[0] - gx) > 0.4:
            break
        post.append(tuple(map(float, p)))
    return v0, pre, post


def test_simulate_bounce_reflects_on_water():
    p0, v0 = np.array([5.0, 10.0, 0.45]), np.array([15.0, 0.0, -4.0])
    ts = np.arange(0, 0.45, 0.02)          # un seul rebond modélisé : fenêtre avant le 2e impact
    P = simulate_bounce(p0, v0, ts, 0.6, 0.8, 0.11)
    assert P[:, 2].min() >= 0.11 - 0.02                    # ne passe jamais sous l'eau
    assert P[-1, 2] > 0.11 and np.all(np.isfinite(P))
    assert P[-1, 0] - P[0, 0] < 0.45 * 15.0               # vitesse horizontale réduite au rebond
    free = simulate(p0, v0, ts)
    assert free[-1, 2] < -1.0                             # sans rebond : sous l'eau


def _video(tmp_path, who, dy, duration=8.0):
    cfg = _cfg()
    L, W = cfg.pool.length, cfg.pool.width
    gx = L if cfg.team_a.defends_left_goal else 0.0
    sgn = 1.0 if gx > L / 2 else -1.0
    gt = players_mod.trajectories(duration, FPS)
    pos = []
    for k in range(20):
        _, x, y = gt[who][k]
        pos.append((x + 0.25, y - 0.15, 0.45))
    a = np.array(pos[-1])
    v0, pre, post = _bounce_path(a, np.array([gx - sgn * 2.5, W / 2 + dy, 0.11]), gx, sgn)
    pos += [(x, y, max(0.11, z)) for x, y, z in pre + post]
    pos += [(gx + sgn * 0.5, pos[-1][1], 0.3)] * (int(duration * FPS) - len(pos))
    video = tmp_path / f"rebond_{who[1]}_{dy}.mp4"
    sv.render(video, duration_s=duration, fps=FPS, players=gt, ball=pos)
    ts = np.arange(0.0, duration + 0.01, 0.5)
    cams = [sv.camera_at(t, duration) for t in ts]
    track = CameraTrack(ts, np.array([Rot.from_matrix(c.R).as_rotvec() for c in cams]),
                        np.array([c.K[0, 0] for c in cams]), np.asarray(cams[0].center, float),
                        tuple(cams[0].image_size), {"erreur_deg": 0.1})
    return video, track, cfg, float(np.linalg.norm(v0) * 3.6)


def test_full_pipeline_bounce_shot_into_goal_is_on_target(tmp_path):
    from tracking3d.pipeline import run

    out = []
    for who, dy in ((("A", 3), 0.3), (("A", 1), -0.5), (("A", 3), 2.6)):    # 2 dans le but, 1 à côté (rebond hors cadre)
        video, track, cfg, kmh = _video(tmp_path, who, dy)
        res = run(video, track, tmp_path / f"res_{who[1]}_{dy}", cfg, overlay=False, ocr=False, log=lambda *a: None)
        shots = [e for e in res["events"] if e["type"] == "tir"]
        assert len(shots) == 1 and len(res["events"]) == 1
        ev = shots[0]
        assert ev["rebond"] is True
        assert ev["erreur_reproj_px"] < 3.0
        assert abs(ev["vitesse_kmh"] - kmh) < 3.0           # avant : vitesse surestimée de l'arc unique
        out.append(ev["cadre"])
    assert out == [True, True, False]                     # avant : [False, False, False]


def test_flight_without_bounce_unchanged():
    """Un vol sans rebond (extra vide) garde la trajectoire et le passage au but balistiques simples."""
    cfg = _cfg()
    L, W = cfg.pool.length, cfg.pool.width
    gx = L if cfg.team_a.defends_left_goal else 0.0
    sgn = 1.0 if gx > L / 2 else -1.0
    a = np.array([gx - sgn * 12.0, W / 2, 0.45])
    v0, nf = _aim(a, (gx + sgn * 0.3, W / 2 + 0.4, 0.6))
    fl = Flight(0, nf, a, v0, 0.5, from_player=0)
    assert np.allclose(fl.positions(FPS), simulate(a, v0, np.arange(nf + 1) / FPS))
    ev = classify_flights([fl], {0: {"team": "A", "cls": "A"}}, cfg, FPS)
    assert ev[0]["type"] == "tir" and ev[0]["cadre"] is True and ev[0]["rebond"] is False


def test_fusion_marks_bounce_shot_gesture():
    from tracking3d.fusion import fuse
    ev = {"type": "tir", "t_debut_s": 12.0, "equipe": "A", "de": "A5", "vers": None, "cadre": True, "rebond": True}
    row = fuse([ev], [], auto_align=False)["events"][0]
    assert row["famille"] == "shot" and row["cadre"] is True and row["geste"] == "à la rebondie"
    plain = fuse([dict(ev, rebond=False)], [], auto_align=False)["events"][0]
    assert plain["geste"] == ""
