"""R67 : seconde passe du ballon À PLEINE CADENCE autour des moments clés.

L'analyse tourne à 15 i/s pour suivre le rythme du match ; un tir dure 0,2 à 0,5 s, il n'en reste que 3 à 7
images, et le ballon n'y est vu qu'une fois sur deux. Ici on relit la vidéo d'origine (60 i/s, pleine
résolution) seulement sur de courtes fenêtres (tirs candidats, coups de sifflet, changements de possession,
buts), avec la même calibration, le même détecteur et le même tri appris du ballon que l'analyse.
Résultat : la position du ballon image par image dans la caméra virtuelle de l'analyse, puis sur le bassin.
"""
from __future__ import annotations

import copy
import pickle
from pathlib import Path

import numpy as np


def _context(job_dir):
    from .ball_learn import job_context
    d = Path(job_dir)
    c = pickle.loads((d / "resultats" / "etape_ballon.pkl").read_bytes())
    track, k1, _cfg2 = job_context(d, copy.deepcopy(c["cfg"]))
    return c, track, k1


def scan(job_dir, video, windows_s, step=1, sorter_path=None, log=lambda *a: None):
    """windows_s : [(t0, t1)] en secondes de vidéo. Renvoie {frame_video: [Detection virtuelle, ...]} et fps vidéo."""
    import cv2
    from dataclasses import replace
    from . import ball_learn
    from .detect import Detector
    from .pipeline import _BallWorldFilter, _to_virtual
    from .video import open_video
    from .world_fit import undistort_image
    c, track, k1 = _context(job_dir)
    cfg, vcam = c["cfg"], c["vcam"]
    sorter = ball_learn.load_sorter(sorter_path) if sorter_path else None
    cap = open_video(str(video))
    fps_v = cap.get(cv2.CAP_PROP_FPS) or 60.0
    det = None
    out = {}
    multi = len(cfg.ball.ranges) >= 2
    for t0, t1 in windows_s:
        f0, f1 = max(0, int(t0 * fps_v)), int(t1 * fps_v)
        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
        world = _BallWorldFilter(cfg.pool.length, cfg.pool.width)
        f = f0
        while f <= f1:
            ok, fr = cap.read()
            if not ok:
                break
            if (f - f0) % step == 0:
                img = undistort_image(fr, k1)
                cam = track.camera_at(f / fps_v)
                if det is None:
                    det = Detector(cam, cfg)
                else:
                    det.set_camera_if_moved(cam)
                _caps, balls = det.detect_raw(img, hints="ballon")
                if balls and sorter is not None:
                    try:
                        ps = sorter.score(img, balls, [ball_learn.ball_radius(det.cam, cfg, b) for b in balls])
                        thr = 0.5 if multi else 0.35
                        balls = sorted((replace(b, score=p) for b, p in zip(balls, ps) if p >= thr),
                                       key=lambda b: -b.score)[:4 if multi else None]
                    except Exception:  # noqa: BLE001
                        pass
                balls = world.filter(balls, cam)
                out[f] = [_to_virtual(b, cam, vcam) for b in balls]
            f += 1
    cap.release()
    return out, fps_v


def ground_track(dets_by_frame, fps_v, step, cfg, vcam, start_min=None):
    """Trajet du ballon sur le bassin, fenêtre par fenêtre (suivi 2D à la cadence fine puis rétroprojection)."""
    from .ball3d import track_ball_2d, ball_ground_xy
    frames = sorted(dets_by_frame)
    if not frames:
        return {}
    # découpage en fenêtres contiguës
    runs, cur = [], [frames[0]]
    for f in frames[1:]:
        if f - cur[-1] > step:
            runs.append(cur)
            cur = [f]
        else:
            cur.append(f)
    runs.append(cur)
    out = {}
    for r in runs:
        dets = [dets_by_frame[f] for f in r]
        b2 = track_ball_2d(dets, fps_v / step, start_min=start_min)
        xy = ball_ground_xy(vcam, cfg, b2)
        for f, p in zip(r, xy):
            out[f] = p
    return out


SHOT_X_SPEED_MS = 6.0      # tir : le ballon avance vers la cage (axe x, le mieux mesuré) à ≥ 6 m/s…
SHOT_MAX_D0_M = 10.0       # … à moins de 10 m de la ligne de but
GK_LINE_M = 1.9            # retour / arrêt à moins de 1,9 m de la ligne = gardienne ; au-delà = contre


def classify_window(traj, L, W, goal_half_w=1.5, fps=60.0):
    """R67 : lecture d'un tir sur le trajet fin [(t, x, y), ...] (secondes, mètres).
    Règles écrites d'après les actions vérifiées sur Q2 (avis + image) :
      41,9 s contré  : 7,5 m/s vers la cage, demi-tour à 2,1 m de la ligne
      87,9 s arrêt   : 8,8 m/s, s'arrête à 1,7 m de la ligne puis ressort
      618,3 s but    : 12 m/s puis 8 m/s, jusqu'à 1,8 m
      216,3 s passe  : 4 m/s seulement vers le coin -> pas un tir
      109,3 s contre-faute : ballon tenu immobile à 2–3 m -> pas un tir
    Renvoie {"tir": bool, "cage_x", "vitesse_ms", "issue", "t_tir"} ; l'issue « but » n'est donnée que si le
    ballon franchit la ligne entre les poteaux (sinon c'est la feuille / le son qui décide)."""
    P = np.array([p for p in traj if np.isfinite(p[1])], float)
    if len(P) < 8:
        return {"tir": False, "raison": "ballon trop peu vu"}
    t, x, y = P[:, 0], P[:, 1], P[:, 2]
    # lissage léger en x (les sauts d'une image sont des fausses détections)
    xs = np.convolve(x, np.ones(3) / 3, mode="same")
    xs[0], xs[-1] = x[0], x[-1]
    best = None
    for g in (0.0, float(L)):
        d = np.abs(xs - g)
        for i in range(len(P)):
            for j in range(i + 1, min(len(P), i + int(0.45 * fps))):
                dt = t[j] - t[i]
                if dt < 0.08:
                    continue
                gain = d[i] - d[j]
                v = gain / dt
                if d[i] <= SHOT_MAX_D0_M and gain >= 1.5 and v >= SHOT_X_SPEED_MS:
                    if best is None or v > best[0]:
                        best = (v, g, i, j)
    if best is None:
        return {"tir": False, "raison": "aucune avancée rapide vers une cage"}
    v, g, i, j = best
    d = np.abs(xs - g)
    after = np.arange(j, len(P))
    after = after[t[after] <= t[j] + 1.2]
    k_min = after[np.argmin(d[after])] if len(after) else j
    dmin = float(d[k_min])
    yk = float(y[k_min])
    past = d[after] < 0.3
    issue = None
    if past.any():
        yy = y[after][past]
        issue = "but" if np.any(np.abs(yy - W / 2) <= goal_half_w) else "hors cadre"
    elif dmin <= GK_LINE_M:
        issue = "arrêt"
    else:
        # demi-tour avant la gardienne ?
        back = after[(t[after] > t[k_min]) & (d[after] > dmin + 0.5)]
        issue = "contré" if len(back) else "arrêt"
    return {"tir": True, "cage_x": g, "vitesse_ms": round(float(v), 1), "issue": issue,
            "t_tir": round(float(t[i]), 3), "distance_min_m": round(dmin, 2), "y_fin": round(yk, 2)}
