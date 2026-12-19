"""R55 : feuille de match officielle (FFN) calée sur la vidéo.

Le chrono officiel ne tourne que pendant le jeu effectif (il s'arrête à chaque coup de sifflet, après un but,
pendant les temps morts) : le temps de la vidéo n'est donc pas le temps de jeu. On reconstruit un « chrono de
jeu » à partir du ballon : il tourne quand le ballon est en jeu, il s'arrête quand le ballon reste immobile
(coup franc, remise en jeu au centre) ou disparaît longtemps. Ce chrono est remis à l'échelle des 8 minutes de
la période. Des points d'ancrage donnés par l'utilisatrice (« le but est ici ») recalent le tout : entre deux
ancrages, l'écart est réparti au prorata du jeu effectif."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

PERIOD_S = 480.0
DATA = Path(__file__).resolve().parent / "data"


def load_reference(name: str = "ffn_gwp_cnm_145313867.json") -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def running_mask(ball_xy, cfg, fps):
    """True quand le chrono de jeu tourne (ballon en jeu)."""
    from .ball3d import _stoppages
    n = len(ball_xy)
    stop = np.zeros(n, bool)
    for f0, f1, _, _ in _stoppages(ball_xy, cfg, fps):
        stop[f0:f1] = True
    w = int(1.5 * fps)
    ok_all = np.isfinite(ball_xy[:, 0])
    for f in range(0, max(0, n - w)):
        ok = ok_all[f:f + w]
        if ok.sum() >= 0.7 * w:
            q = ball_xy[f:f + w][ok]
            if np.ptp(q[:, 0]) < 0.8 and np.ptp(q[:, 1]) < 1.2:
                stop[f:f + w] = True
    g = 0
    for f in range(n):
        if not ok_all[f]:
            g += 1
        else:
            if g > 3 * fps:
                stop[f - g:f] = True
            g = 0
    return ~stop


def video_times(events, run, fps, start_f=0, anchors=()):
    """Temps vidéo estimé (s) de chaque événement officiel (temps_jeu_s = temps écoulé dans la période).

    anchors : [(temps_jeu_s, frame)] donnés par l'utilisatrice. Sans ancrage : chrono de jeu reconstruit,
    remis à l'échelle de la période. Avec ancrages : interpolation au prorata du jeu effectif entre ancrages."""
    n = len(run)
    cum = np.concatenate([[0.0], np.cumsum(run[start_f:]) / fps])        # jeu effectif depuis le début
    pts = [(0.0, 0.0)]                                                  # (temps de jeu, jeu effectif cumulé)
    for tg, fr in sorted(anchors):
        k = int(min(max(fr - start_f, 0), len(cum) - 1))
        pts.append((float(tg), float(cum[k])))
    if len(pts) == 1:
        pts.append((PERIOD_S, float(cum[-1])))
    elif pts[-1][0] < PERIOD_S:
        # au-delà du dernier ancrage : même rythme que l'ensemble des ancrages
        t1, c1 = pts[-1]
        rate = c1 / t1 if t1 > 0 else 1.0
        pts.append((PERIOD_S, c1 + (PERIOD_S - t1) * rate))
    tg = np.array([p[0] for p in pts])
    cg = np.array([p[1] for p in pts])
    out = []
    for e in events:
        c = float(np.interp(e["temps_jeu_s"], tg, cg))
        k = int(np.searchsorted(cum, c))
        out.append(round((start_f + min(k, n - 1)) / fps, 1))
    return out


def period_start(ball_xy, cfg, fps, search_s=60.0):
    """Début de la période = sprint : le ballon posé au centre est pris par la première joueuse arrivée.
    Renvoie (frame où le ballon quitte le centre, frame estimée du coup de sifflet ≈ 3 s avant) ou (None, 0)."""
    L = cfg.pool.length
    n = min(len(ball_xy), int(search_s * fps))
    x = ball_xy[:n, 0]
    for f in range(n):
        if np.isfinite(x[f]) and abs(x[f] - L / 2) < 3.0:
            seg = x[f:min(n, f + int(4 * fps))]
            far = np.isfinite(seg) & (np.abs(seg - L / 2) > 3.0)
            if far.any():
                f_take = f + int(np.argmax(far))
                return f_take, max(0, f_take - int(3 * fps))
    return None, 0
