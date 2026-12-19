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


TOUCH_M = 1.5              # joueuse « au ballon » : à moins de 1,5 m


def _nearest(players, k, xy, max_d=TOUCH_M):
    """(distance, équipe, rôle) de la joueuse la plus proche du point xy à l'image d'analyse k."""
    best = None
    for p in players.values():
        tr = p.get("traj")
        if tr is None or p.get("team") not in ("A", "B"):
            continue
        for kk in (k, k - 1, k + 1, k - 2, k + 2):
            if 0 <= kk < len(tr) and np.isfinite(tr[kk, 0]):
                d = float(np.hypot(tr[kk, 0] - xy[0], tr[kk, 1] - xy[1]))
                if d <= max_d and (best is None or d < best[0]):
                    best = (d, p["team"], "GK" if p.get("cls") == "GK" else "champ")
                break
    return best


def _nearest_role(players, k, xy, team, role, max_d):
    best = None
    for p in players.values():
        tr = p.get("traj")
        if tr is None or p.get("team") != team or (("GK" if p.get("cls") == "GK" else "champ") != role):
            continue
        for kk in (k, k - 1, k + 1, k - 2, k + 2):
            if 0 <= kk < len(tr) and np.isfinite(tr[kk, 0]):
                d = float(np.hypot(tr[kk, 0] - xy[0], tr[kk, 1] - xy[1]))
                if d <= max_d and (best is None or d < best):
                    best = d
                break
    return best


def read_action(traj, players, cfg, fps_a, start_s, fps=60.0):
    """R68 : lecture d'une fenêtre en croisant le trajet fin du ballon et les positions des joueuses.
    - Tir (classify_window) puis, là où le ballon s'arrête ou repart : gardienne adverse au ballon = arrêt ;
      défenseuse de champ = contré ; coéquipière de celle qui tire = passe (pas un tir).
    - Sans tir vu : gardienne qui garde le ballon ≥ 0,5 s = arrêt (le tir était caché).
    Renvoie la lecture complétée (« preuve » dit ce qui a décidé)."""
    L, W = cfg.pool.length, cfg.pool.width
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    res = classify_window(traj, L, W, fps=fps)
    P = np.array([p for p in traj if np.isfinite(p[1])], float)
    if not len(P):
        return res
    kf = lambda t: int(round((t - start_s) * fps_a))
    if res.get("tir"):
        g = res["cage_x"]
        attacker = "A" if (g == L) == bool(left_def["A"]) else "B"
        defender = "B" if attacker == "A" else "A"
        res["equipe"] = attacker
        # point où le ballon s'arrête / repart : le plus près de la cage dans la seconde qui suit le tir
        after = P[(P[:, 0] >= res["t_tir"]) & (P[:, 0] <= res["t_tir"] + 1.2)]
        if len(after):
            kmin = int(np.argmin(np.abs(after[:, 1] - g)))
            te, xe, ye = after[kmin]
            dline = abs(xe - g)
            # près de la ligne, la gardienne prime (il y a toujours du monde devant la cage)
            gk = _nearest_role(players, kf(te), (xe, ye), defender, "GK", 2.0)
            who = _nearest(players, kf(te), (xe, ye))
            if gk is not None and dline <= 3.0:
                res["issue"], res["preuve"] = "arrêt", f"gardienne au ballon ({gk:.1f} m)"
            elif who is not None and dline > 2.5:
                d, team, role = who
                if team == defender and role != "GK":
                    res["issue"], res["preuve"] = "contré", f"défenseuse au ballon à {dline:.1f} m de la ligne ({d:.1f} m)"
                elif team == attacker and dline > 4.0 and res.get("issue") != "but":
                    res["tir"], res["issue"], res["preuve"] = False, "passe", f"coéquipière au ballon ({d:.1f} m)"
        return res
    # pas de tir vu : la gardienne garde-t-elle le ballon ?
    held = {}
    for t, x, y in P:
        who = _nearest(players, kf(t), (x, y), max_d=1.0)
        if who is not None and who[2] == "GK":
            held[who[1]] = held.get(who[1], 0) + 1
    for team, nb in held.items():
        if nb / fps >= 0.5:
            attacker = "B" if team == "A" else "A"
            return {"tir": True, "equipe": attacker, "issue": "arrêt", "preuve": f"gardienne garde le ballon {nb / fps:.1f} s",
                    "cage_x": (L if left_def[attacker] else 0.0)}
    return res
