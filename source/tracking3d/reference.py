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


GOAL_DEAD_MIN_S = 8.0     # un but arrête le chrono au moins 8 s (retour au centre)
PLAY_STOP_RATIO = 1.15    # entre deux reprises : ≈ 15 % d'arrêts courts (coups francs)


def _restart_score(players, cfg, fps, n, w_s):
    """Scène de remise en jeu juste avant un sifflet : les deux équipes chacune dans une moitié (0..1)."""
    L = cfg.pool.length
    a, b = int((w_s - 8) * fps), int((w_s - 0.5) * fps)
    a, b = max(0, a), min(n, b)
    if b <= a:
        return 0.0
    left = {"A": [], "B": []}
    for p in players.values():
        if p.get("team") not in ("A", "B") or p.get("cls") == "GK" or p.get("traj") is None:
            continue
        x = p["traj"][a:b, 0]
        x = x[np.isfinite(x)]
        left[p["team"]].extend((x < L / 2).tolist())
    if len(left["A"]) < 10 or len(left["B"]) < 10:
        return 0.0
    return abs(float(np.mean(left["A"])) - float(np.mean(left["B"])))


def align_goals(whistles_s, goal_game_s, t_start, t_end, score_fn, goal_teams=None, detected=None):
    """Sifflet de REPRISE après chaque but (le chrono officiel repart à ce sifflet, au temps du but).
    Programmation dynamique : l'écart vidéo entre deux reprises = temps de jeu officiel + arrêts ; on attend
    ≈ 15 % d'arrêts courts + ≈ 20 s après le but, et on favorise les sifflets précédés d'une scène de
    remise en jeu (équipes séparées dans leur moitié). Renvoie une reprise (s) ou None par but."""
    cands = [w for w in whistles_s if t_start + 5 < w < t_end - 1]
    sc = {w: score_fn(w) for w in cands}
    prev = [(t_start, 0.0, 0.0, [])]
    for k, g in enumerate(goal_game_s):
        cur = []
        for r in cands + [None]:
            best = None
            for rv, rg, c, path in prev:
                play = g - rg
                if r is None:
                    if k == len(goal_game_s) - 1:
                        cand = (rv, g, c + 15.0, path + [None])
                        best = cand if best is None or cand[2] < best[2] else best
                    continue
                if r <= rv:
                    continue
                dead = (r - rv) - play
                if dead < GOAL_DEAD_MIN_S or dead > play * 0.8 + 45:
                    continue
                cost = c + abs(dead - (play * (PLAY_STOP_RATIO - 1) + 20)) - 40 * sc[r]
                # R60 : reprise reconnue par la détection des buts (scène de remise en jeu) : fort bonus si
                # l'équipe qui a marqué est la même que sur la feuille, pénalité sinon (Q3 : 00:33 calé 49 s trop tôt)
                if detected:
                    d_ = next((t for rr, t in detected if abs(rr - r) <= 1.0), "absent")
                    if d_ != "absent":
                        same = goal_teams is None or d_ is None or d_ == goal_teams[k]
                        cost += -60.0 if same else 60.0
                if best is None or cost < best[2]:
                    best = (r, g, cost, path + [r])
            if best is not None:
                cur.append(best)
        if not cur:
            return [None] * len(goal_game_s)
        prev = cur
    return min(prev, key=lambda x: x[2])[3]


def goal_moment(ball_xy, cfg, fps, restart_s, prev_restart_s):
    """Moment du but ≈ dernier passage du ballon devant une cage (≤ 4,5 m) avant la reprise, moins 3 s
    (la gardienne repêche le ballon après le but). Mesuré sur Q2 GWP–CNM : ± 5 s."""
    L = cfg.pool.length
    a = int(max(prev_restart_s + 3, restart_s - 50) * fps)
    b = int((restart_s - 6) * fps)
    x = ball_xy[a:b, 0]
    idx = np.flatnonzero(np.isfinite(x) & ((x < 4.5) | (x > L - 4.5)))
    if not len(idx):
        return restart_s - 20.0
    return (a + idx[-1]) / fps - 3.0


def align_period(events, whistles_s, horn_s, ball_xy, players, cfg, fps):
    """Temps vidéo (s) de chaque événement officiel d'une période, d'après les sifflets et le ballon.
    Renvoie (liste de dicts {t_video_s, reprise_s?}, infos)."""
    n = len(ball_xy)
    t_start = whistles_s[0] if whistles_s else 0.0
    t_end = horn_s if horn_s else min(n / fps, t_start + PERIOD_S * 1.5)
    goals = [e for e in events if e["type"].startswith("but")]
    try:
        det = [(g["reprise_s"], g["equipe"]) for g in detect_goals(whistles_s, ball_xy, players, cfg, fps, t_start=t_start)]
    except Exception:  # noqa: BLE001
        det = []
    restarts = align_goals(whistles_s, [e["temps_jeu_s"] for e in goals], t_start, t_end,
                           lambda w: _restart_score(players, cfg, fps, n, w),
                           goal_teams=[e["equipe"] for e in goals], detected=det)
    # points (temps de jeu, temps vidéo) : début, puis pour chaque but (moment du but, reprise)
    anchors = [(0.0, t_start)]
    prev_r = t_start
    goal_v = {}
    for e, r in zip(goals, restarts):
        if r is None:
            gv = prev_r + (e["temps_jeu_s"] - anchors[-1][0]) * PLAY_STOP_RATIO
            goal_v[id(e)] = (gv, None)
            continue
        gv = goal_moment(ball_xy, cfg, fps, r, prev_r)
        goal_v[id(e)] = (gv, r)
        anchors.append((e["temps_jeu_s"], gv))
        anchors.append((e["temps_jeu_s"] + 1e-3, r))
        prev_r = r
    anchors.append((PERIOD_S, t_end))
    tg = np.array([a[0] for a in anchors])
    tv = np.array([a[1] for a in anchors])
    out = []
    for e in events:
        if id(e) in goal_v:
            gv, r = goal_v[id(e)]
            out.append({"t_video_s": round(float(gv), 1), "reprise_s": round(float(r), 1) if r else None})
        else:
            tv_e = float(np.interp(e["temps_jeu_s"], tg, tv))
            # exclusion, penalty, temps mort… : toujours sur un coup de sifflet -> le plus proche à ± 6 s
            near = [w for w in whistles_s if abs(w - tv_e) <= 6.0]
            if near:
                tv_e = min(near, key=lambda w: abs(w - tv_e))
            out.append({"t_video_s": round(tv_e, 1), "reprise_s": None, "sur_sifflet": bool(near)})
    return out, {"debut_s": round(t_start, 1), "fin_s": round(t_end, 1), "nb_sifflets": len(whistles_s),
                 "reprises": [round(r, 1) if r else None for r in restarts]}


def _field_speed(players, fps, n, w_s):
    """Vitesse médiane des joueuses de champ (m/s) sur les 8 s avant w_s : faible pendant une remise en jeu,
    forte pendant une transition (où les équipes sont aussi un instant chacune dans une moitié)."""
    a, b = max(0, int((w_s - 8) * fps)), min(n, int((w_s - 0.5) * fps))
    v = []
    for p in players.values():
        if p.get("cls") == "GK" or p.get("traj") is None:
            continue
        x = np.asarray(p["traj"], float)[a:b]
        if len(x) < 2:
            continue
        d = np.hypot(*np.diff(x, axis=0).T) * fps
        v.extend(d[np.isfinite(d)].tolist())
    return float(np.median(v)) if v else 0.0


def _ball_centre_dist(ball_xy, cfg, fps, w_s):
    L = cfg.pool.length
    a, b = max(0, int((w_s - 8) * fps)), int((w_s - 0.5) * fps)
    x = ball_xy[a:b, 0]
    x = x[np.isfinite(x)]
    return float(np.median(np.abs(x - L / 2))) if len(x) else 99.0


def detect_goals(whistles_s, ball_xy, players, cfg, fps, t_start=0.0, sep_min=0.25, centre_max_m=3.5,
                 sep_blind=0.5, scene_s=15.0, speed_max=1.8):
    """R56 : buts SANS feuille de match. Après un but, le jeu reprend au centre sur un coup de sifflet, les
    deux équipes chacune dans leur moitié. Un sifflet précédé (8 s) d'équipes séparées (≥ 0,25) et d'un ballon
    au centre (≤ 3,5 m) — ou d'équipes nettement séparées (≥ 0,5) si le ballon n'est pas vu — est un sifflet
    de la scène de remise en jeu, si les joueuses sont presque immobiles (< 1,8 m/s ; une transition rapide
    sépare aussi les équipes un instant) (plusieurs sifflets à moins de 15 s = une scène) ; la REPRISE est le premier
    sifflet après lequel le ballon quitte le centre. Le but a eu lieu au dernier passage du ballon devant une cage ; il est marqué par l'équipe
    qui attaque cette cage. Vérifié à l'image sur GWP–CNM : voir etat_actions_19dec (Q1 et Q2)."""
    L = cfg.pool.length
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    n = len(ball_xy)
    cands = []
    for w in whistles_s:
        if w <= t_start + 5:
            continue
        sep = _restart_score(players, cfg, fps, n, w)
        bc = _ball_centre_dist(ball_xy, cfg, fps, w)
        if ((sep >= sep_min and bc <= centre_max_m) or (sep >= sep_blind and bc >= 99.0)) \
                and _field_speed(players, fps, n, w) < speed_max:
            cands.append(w)
    scenes = []
    for w in cands:                       # une scène = sifflets à moins de 15 s ; reprise = le dernier
        if scenes and w - scenes[-1][-1] <= scene_s:
            scenes[-1].append(w)
        else:
            scenes.append([w])
    out, last = [], t_start
    def departs(w):                       # le ballon quitte le centre (> 4 m) dans les 6 s : le jeu a repris
        a, b = int(w * fps), min(n, int((w + 6) * fps))
        x = ball_xy[a:b, 0]
        x = x[np.isfinite(x)]
        return bool(len(x)) and float(np.max(np.abs(x - L / 2))) > 4.0
    for sc in scenes:
        w = next((v for v in sc if departs(v)), sc[0])
        gm = goal_moment(ball_xy, cfg, fps, sc[0], last)
        f = int(round((gm + 3.0) * fps))
        a = max(0, int((sc[0] - 50) * fps))
        x = ball_xy[a:max(a + 1, int((sc[0] - 6) * fps)), 0]
        x = x[np.isfinite(x) & ((x < 4.5) | (x > L - 4.5))]
        side = None if not len(x) else (L if x[-1] > L / 2 else 0.0)
        team = None
        if side is not None:
            team = "A" if (side == L) == bool(left_def["A"]) else "B"     # A attaque la cage de droite si elle défend la gauche
        out.append({"but_s": round(gm, 1), "reprise_s": round(w, 1), "equipe": team,
                    "cage_x_m": side, "frame_but": max(0, f - int(3 * fps))})
        last = w
    return out
