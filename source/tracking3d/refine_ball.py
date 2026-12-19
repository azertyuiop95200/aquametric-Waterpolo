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
