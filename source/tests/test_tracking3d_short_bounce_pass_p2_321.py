"""P2-321 (banc P2-305 avec ballon, chaîne ``tracking3d.pipeline.run`` complète sous panoramique, 10 i/s) : passe
« à la rebondie » vers une coéquipière QUI NAGE (piste du passage 200).

Avant : une passe courte (4 m, rebond ~1 m devant la receveuse) ne laissait que 3 images de vol libre entre les deux
possessions ; ``cfg.min_flight_frames`` (4 images, réglé pour 30 i/s) l'écartait -> aucune passe comptée. Le seuil est
maintenant exprimé en durée (inchangé à 25-30 i/s, 3 images à 10 i/s, 8 à 60 i/s où 4 images ne font que 0,07 s)."""
import numpy as np

from tests.test_tracking3d_goal_on_target_p2_319 import FPS, CameraTrack, Rot, _cfg, players_mod, sv
from tracking3d.ball3d import min_flight_frames, simulate
from tracking3d.config import Config


def test_min_flight_frames_is_a_duration():
    cfg = Config()
    assert cfg.min_flight_frames == 4
    assert [min_flight_frames(cfg, f) for f in (10, 15, 25, 30, 50, 60)] == [3, 3, 4, 4, 7, 8]
    assert min_flight_frames(cfg, 0) == 4                  # cadence inconnue : réglage d'origine


def _bounce_pass_video(tmp_path, frm, to, duration=8.0, e=0.55, keep=0.75):
    gt = players_mod.trajectories(duration, FPS)
    pos = []
    for k in range(20):
        _, x, y = gt[frm][k]
        pos.append((x + 0.25, y - 0.15, 0.45))
    a = np.array(pos[-1])
    _, bx, by = gt[to][30]
    b = np.array([bx + 0.25, by - 0.15, 0.45])
    bp = a + (b - a) * 0.7
    bp[2] = 0.11
    T1 = 0.55
    nf = int(round(T1 * FPS))
    v0 = (bp - a) / T1
    v0[2] += 0.5 * 9.81 * T1
    pre = [tuple(map(float, p)) for p in simulate(a, v0, np.arange(1, nf + 1) / FPS)]
    q = simulate(a, v0, [T1 - 0.005, T1])
    v = (q[1] - q[0]) / 0.005
    vb = np.array([v[0] * keep, v[1] * keep, -v[2] * e])
    post = []
    for p in simulate(bp, vb, np.arange(1, 30) / FPS):     # jusqu'à la main de la receveuse (qui nage)
        post.append(tuple(map(float, p)))
        _, rx, ry = gt[to][min(20 + nf + len(post), len(gt[to]) - 1)]
        if np.hypot(p[0] - rx - 0.25, p[1] - ry + 0.15) < 0.5 or p[2] < 0.11:
            break
    pos += [(x, y, max(0.11, z)) for x, y, z in pre + post]
    while len(pos) < int(duration * FPS):                   # puis tenu par la receveuse
        _, x, y = gt[to][len(pos)]
        pos.append((x + 0.25, y - 0.15, 0.45))
    video = tmp_path / f"passe_{frm[1]}_{to[1]}.mp4"
    sv.render(video, duration_s=duration, fps=FPS, players=gt, ball=pos)
    ts = np.arange(0.0, duration + 0.01, 0.5)
    cams = [sv.camera_at(t, duration) for t in ts]
    track = CameraTrack(ts, np.array([Rot.from_matrix(c.R).as_rotvec() for c in cams]),
                        np.array([c.K[0, 0] for c in cams]), np.asarray(cams[0].center, float),
                        tuple(cams[0].image_size), {"erreur_deg": 0.1})
    return video, track, gt


def _identity(players, gt):
    ident = {}
    for p in players.values():
        tr = np.asarray(p["traj"], float)
        ok = np.flatnonzero(np.isfinite(tr[:, 0]))
        ident[p["label"]] = min(gt, key=lambda key: np.mean([np.hypot(tr[k, 0] - gt[key][k][1],
                                                                       tr[k, 1] - gt[key][k][2]) for k in ok]))
    return ident


def test_full_pipeline_short_bounce_pass_to_swimming_teammate_is_a_pass(tmp_path):
    from tracking3d.pipeline import run

    for frm, to in ((("A", 3), ("A", 1)), (("A", 3), ("A", 5))):
        video, track, gt = _bounce_pass_video(tmp_path, frm, to)
        res = run(video, track, tmp_path / f"res_{to[1]}", _cfg(), overlay=False, ocr=False, log=lambda *a: None)
        ident = _identity(res["players"], gt)
        ev = res["events"]
        assert len(ev) == 1                                  # avant (A3 -> A1) : aucun événement
        assert ev[0]["type"] == "passe" and ev[0]["equipe"] == "A"
        assert ident[ev[0]["de"]] == frm and ident[ev[0]["vers"]] == to
        assert ev[0]["erreur_reproj_px"] < 3.0
