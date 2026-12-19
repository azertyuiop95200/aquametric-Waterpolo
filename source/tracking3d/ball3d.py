"""Ballon : suivi 2D, possession, reconstruction 3D des trajectoires en vol, événements.

Reconstruction 3D d'un vol (passe ou tir) : entre la dernière image où une joueuse tient
le ballon et la première où une joueuse le récupère, le ballon suit une trajectoire
balistique (gravité + traînée de l'air). On estime les 6 inconnues (position et vitesse
initiales 3D) en minimisant l'écart, en pixels, entre la trajectoire projetée par la
caméra calibrée et les positions détectées du ballon. Une seule caméra suffit car la
gravité fixe l'échelle verticale. Résultat : hauteur, distance, vitesse de lancer.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import math

import numpy as np
from scipy.optimize import least_squares

G = 9.81
DRAG_K = 0.024   # 0.5*rho*Cd*A/m pour un ballon de water-polo (~0.43 kg, 0.21 m)


# ---------------------------------------------------------------- suivi 2D
def drop_persistent(ball_dets_per_frame, cell=14, frac=0.03, min_frames=150):
    """R39 : écarte les candidats qui reviennent au même endroit (repère stabilisé) dans une grande partie des
    images : sac de ballons de réserve au bord du bassin, flotteur fixe… (vu sur Q2 : le sac, reconnu comme
    « ballon » par le tri, était suivi). Un vrai ballon ne reste pas des minutes à la même place."""
    from collections import Counter
    n = len(ball_dets_per_frame)
    cnt = Counter()
    for cands in ball_dets_per_frame:
        seen = {(int(c.u // cell), int(c.v // cell)) for c in cands}
        cnt.update(seen)
    lim = max(min_frames, frac * n)
    bad = set()
    for (i, j), k in cnt.items():
        if k > lim:
            bad.update((i + di, j + dj) for di in (-1, 0, 1) for dj in (-1, 0, 1))
    if not bad:
        return ball_dets_per_frame
    return [[c for c in cands if (int(c.u // cell), int(c.v // cell)) not in bad] for cands in ball_dets_per_frame]


def track_ball_2d(ball_dets_per_frame, fps, start_min=None):
    """Choisit au plus un candidat ballon par image -> tableau (n,3) u,v,r (NaN si absent).
    start_min (R40, hystérésis) : note minimale pour (re)commencer une piste ; une fois le ballon suivi, un
    candidat plus faible est accepté s'il est là où la piste l'attend (ballon lointain, petit ou flou : vu sur
    les avis du 17/12, notes 0,5–0,6 sur des ballons nets mais éloignés)."""
    ball_dets_per_frame = drop_persistent(ball_dets_per_frame)
    n = len(ball_dets_per_frame)
    out = np.full((n, 3), np.nan)
    last, vel, gap = None, np.zeros(2), 99
    for f, cands in enumerate(ball_dets_per_frame):
        if not cands:
            gap += 1
            continue
        strong = [c for c in cands if start_min is None or c.score >= start_min]
        if last is not None and gap < int(1.5 * fps):
            pred = last + vel * gap
            gate = 70 + 25 * gap
            d = [np.hypot(c.u - pred[0], c.v - pred[1]) for c in cands]
            j = int(np.argmin(d))
            if d[j] > gate:
                if gap < 6 or not strong:
                    gap += 1
                    continue
                cands = strong
                j = int(np.argmax([c.score for c in cands]))
        else:
            if not strong:
                gap += 1
                continue
            cands = strong
            j = int(np.argmax([c.score for c in cands]))
        c = cands[j]
        p = np.array([c.u, c.v])
        if last is not None and gap < 5:
            vel = 0.6 * vel + 0.4 * (p - last) / gap
        else:
            vel = np.zeros(2)
        last, gap = p, 1
        out[f] = (c.u, c.v, c.r_px)
    return out


# ---------------------------------------------------------------- physique
def simulate(p0, v0, ts, drag=DRAG_K):
    """Positions 3D aux instants ts (s, relatifs à p0) avec gravité + traînée quadratique.

    R28 : intégration RK4 en flottants Python (pas de petits tableaux numpy dans la boucle), pas de
    1/30 s (au plus ; un pas s arrête aussi à chaque image demandée). Même résultat que l ancien schéma
    (point milieu, 1/400 s) à moins de 0,01 mm sur 3 s de vol,
    environ 15 fois plus rapide : l'ajustement des vols l'appelle des milliers de fois."""
    ts = np.asarray(ts, float)
    out = np.empty((len(ts), 3))
    px, py, pz = (float(c) for c in p0)
    vx, vy, vz = (float(c) for c in v0)
    t = 0.0
    h = 1.0 / 30
    g = float(G)
    k_ = float(drag)
    sqrt = math.sqrt

    def acc(ux, uy, uz):
        s_ = k_ * sqrt(ux * ux + uy * uy + uz * uz)
        return -s_ * ux, -s_ * uy, -g - s_ * uz

    for k in np.argsort(ts):
        target = float(ts[k])
        while t + 1e-12 < target:
            dt = min(h, target - t)
            a1 = acc(vx, vy, vz)
            v2 = (vx + a1[0] * dt / 2, vy + a1[1] * dt / 2, vz + a1[2] * dt / 2)
            a2 = acc(*v2)
            v3 = (vx + a2[0] * dt / 2, vy + a2[1] * dt / 2, vz + a2[2] * dt / 2)
            a3 = acc(*v3)
            v4 = (vx + a3[0] * dt, vy + a3[1] * dt, vz + a3[2] * dt)
            a4 = acc(*v4)
            px += dt / 6 * (vx + 2 * v2[0] + 2 * v3[0] + v4[0])
            py += dt / 6 * (vy + 2 * v2[1] + 2 * v3[1] + v4[1])
            pz += dt / 6 * (vz + 2 * v2[2] + 2 * v3[2] + v4[2])
            vx += dt / 6 * (a1[0] + 2 * a2[0] + 2 * a3[0] + a4[0])
            vy += dt / 6 * (a1[1] + 2 * a2[1] + 2 * a3[1] + a4[1])
            vz += dt / 6 * (a1[2] + 2 * a2[2] + 2 * a3[2] + a4[2])
            t += dt
        out[k] = (px, py, pz)
    return out


@dataclass
class Flight:
    f_start: int
    f_end: int
    p0: np.ndarray
    v0: np.ndarray
    rms_px: float
    from_player: int | None = None
    to_player: int | None = None
    kind: str = "vol"
    extra: dict = field(default_factory=dict)

    @property
    def speed_kmh(self):
        return float(np.linalg.norm(self.v0) * 3.6)

    def positions(self, fps):
        ts = (np.arange(self.f_start, self.f_end + 1) - self.f_start) / fps
        return simulate(self.p0, self.v0, ts)


def fit_flight(cam, frames, uv, fps, start_hint=None, end_hint=None, end_frame=None):
    """frames (k,), uv (k,2). Retourne (p0, v0, rms_px) ; t=0 à frames[0]."""
    f0 = frames[0]
    ts = (np.asarray(frames) - f0) / fps
    # initialisation : positions au sol à hauteur de main
    X0 = cam.backproject_to_height(uv[0], 0.5) if start_hint is None else start_hint
    X1 = cam.backproject_to_height(uv[-1], 0.5)
    if end_hint is not None:
        X1 = end_hint
    T = max(ts[-1], 1.0 / fps)
    if end_frame is not None:
        T = max((end_frame - f0) / fps, T)
    vxy = (X1[:2] - X0[:2]) / T
    vz = (X1[2] - X0[2]) / T + G * T / 2
    x0 = np.r_[X0, vxy, vz]

    def resid(x):
        P = simulate(x[:3], x[3:], ts)
        r = (cam.project(P) - uv).ravel()
        extra = []
        if start_hint is not None:
            extra.append((x[:3] - start_hint) / 0.6 * 3)
        if end_hint is not None and end_frame is not None:
            Pe = simulate(x[:3], x[3:], [(end_frame - f0) / fps])[0]
            extra.append((Pe - end_hint) / 0.8 * 3)
        extra.append([min(0, x[2]) * 50])      # départ au-dessus de l'eau
        return np.concatenate([r] + [np.ravel(e) for e in extra])

    # R29 : 60 évaluations suffisent à un vol réel (convergence en ~15-30) ; sur des détections parasites,
    # l'ancien plafond de 200 faisait l'essentiel du temps pour un vol de toute façon rejeté ensuite.
    res = least_squares(resid, x0, loss="soft_l1", f_scale=3.0, max_nfev=60, xtol=1e-6)
    P = simulate(res.x[:3], res.x[3:], ts)
    rms = float(np.sqrt(np.mean(np.sum((cam.project(P) - uv) ** 2, 1))))
    return res.x[:3], res.x[3:], rms


# ------------------------------------------------------------ possession
def compute_possession(cam, cfg, ball2d, players, fps):
    """players: dict pid -> dict(traj (n,2), pix (n,3), team). Retourne holder (n,) (-1 = aucun)."""
    n = len(ball2d)
    holder = np.full(n, -1)
    pids = list(players)
    if not pids:
        return holder
    P = np.stack([players[p]["traj"] for p in pids])       # (k,n,2)
    PX = np.stack([players[p]["pix"] for p in pids])       # (k,n,3)
    # vitesse apparente du ballon (m/s, à hauteur de main) : un ballon tenu suit la joueuse
    # (< ~3.5 m/s), un ballon passé ou tiré va beaucoup plus vite.
    Xh_all = cam.backproject_to_height(np.nan_to_num(ball2d[:, :2], nan=0), cfg.hand_height_m)
    Xh_all[~np.isfinite(ball2d[:, 0])] = np.nan
    sp = np.full(n, np.nan)
    sp[1:] = np.hypot(*(np.diff(Xh_all[:, :2], axis=0).T)) * fps
    fast = np.zeros(n, bool)
    for f in range(n):
        w = sp[max(0, f - 1):f + 3]
        w = w[np.isfinite(w)]
        fast[f] = len(w) >= 2 and np.median(w) > 4.0
    for f in range(n):
        if not np.isfinite(ball2d[f, 0]) or fast[f]:
            continue
        Xh = cam.backproject_to_height(ball2d[f, :2], cfg.hand_height_m)
        d = np.hypot(P[:, f, 0] - Xh[0], P[:, f, 1] - Xh[1])
        # proximité image : le ballon tenu reste collé à la tête (quelques rayons de bonnet)
        dpx = np.hypot(PX[:, f, 0] - ball2d[f, 0], PX[:, f, 1] - ball2d[f, 1])
        rcap = np.where(np.isfinite(PX[:, f, 2]), PX[:, f, 2], 10)
        # R52 : le test « près de la tête à l'image » comparait le ballon (caméra VIRTUELLE, fixe) aux bonnets
        # (pixels de l'image réelle, caméra qui tourne) : faux dès que la caméra bouge -> possession rejetée
        # (12 % du temps sur Q2). On ne garde que la distance au sol, avec une marge pour le bras tendu.
        ok = d < max(cfg.possession_radius_m, 1.8)
        d = np.where(ok & np.isfinite(d), d, np.inf)
        if np.isfinite(d.min()):
            holder[f] = pids[int(np.argmin(d))]
    # lissage : on comble les trous courts, on supprime les possessions trop brèves
    holder = _fill_short_gaps(holder, max_gap=2)
    holder = _remove_short_runs(holder, min_len=3)
    return holder


def _runs(a):
    out, s = [], 0
    for i in range(1, len(a) + 1):
        if i == len(a) or a[i] != a[s]:
            out.append((s, i - 1, a[s]))
            s = i
    return out


def _fill_short_gaps(h, max_gap):
    h = h.copy()
    runs = _runs(h)
    for k in range(1, len(runs) - 1):
        s, e, v = runs[k]
        if v == -1 and e - s + 1 <= max_gap and runs[k - 1][2] == runs[k + 1][2] != -1:
            h[s:e + 1] = runs[k - 1][2]
    return h


def _remove_short_runs(h, min_len):
    h = h.copy()
    for s, e, v in _runs(h):
        if v != -1 and e - s + 1 < min_len:
            h[s:e + 1] = -1
    return h


# ---------------------------------------------------------------- 3D complet
def reconstruct_ball(cam, cfg, ball2d, holder, players, fps):
    """Retourne (ball3d (n,3), state (n,) str, flights [Flight])."""
    n = len(ball2d)
    ball3d = np.full((n, 3), np.nan)
    state = np.array(["inconnu"] * n, dtype=object)
    flights = []
    for f in range(n):
        if holder[f] != -1 and np.isfinite(ball2d[f, 0]):
            ball3d[f] = cam.backproject_to_height(ball2d[f, :2], cfg.hand_height_m)
            state[f] = "tenu"
        elif holder[f] != -1:
            xy = players[holder[f]]["traj"][f]
            ball3d[f] = (xy[0], xy[1], cfg.hand_height_m)
            state[f] = "tenu"
    max_len = max(cfg.min_flight_frames, int(round(getattr(cfg, "max_flight_s", 3.5) * fps)))
    max_gap = max(2, int(round(0.3 * fps)))
    segments = []
    for s, e, v in _runs(holder):
        if v != -1:
            continue
        if e - s + 1 <= max_len:
            segments.append((s, e))
            continue
        # R29 : aucun vol ne dure plus de quelques secondes. Une longue période sans possession (ballon non
        # vu, mêlée, arrêt de jeu) est découpée aux trous d'observation ; seuls les morceaux assez courts
        # sont ajustés comme des vols, sans s'accrocher aux possessions éloignées. Sinon l'ajustement
        # intégrait des minutes de « vol » : très lent et physiquement faux.
        fr_all = np.arange(s, e + 1)
        ob = fr_all[np.isfinite(ball2d[fr_all, 0])]
        if len(ob) == 0:
            continue
        cuts = np.flatnonzero(np.diff(ob) > max_gap)
        starts = np.r_[0, cuts + 1]
        ends = np.r_[cuts, len(ob) - 1]
        for i0, i1 in zip(starts, ends):
            cs, ce = int(ob[i0]), int(ob[i1])
            if ce - cs + 1 <= max_len:
                segments.append((cs, ce))
            else:
                part = ob[i0:i1 + 1]
                Xw = cam.backproject_to_height(ball2d[part, :2], cfg.ball_radius_m)
                spd = np.hypot(*(np.diff(Xw[:, :2], axis=0).T)) * fps / np.maximum(1, np.diff(part))
                if len(spd) and np.nanmedian(spd) < 2.5:      # ballon lent : libre sur l'eau
                    ball3d[part] = Xw
                    state[cs:ce + 1] = "libre"
    for s, e in segments:
        frames = np.arange(s, e + 1)
        obs = frames[np.isfinite(ball2d[frames, 0])]
        if len(obs) < cfg.min_flight_frames:
            continue
        a = holder[s - 1] if s > 0 else -1
        b = holder[e + 1] if e + 1 < n else -1
        start_hint = ball3d[s - 1] if a != -1 else None
        end_hint = ball3d[e + 1] if b != -1 else None
        f0 = s - 1 if a != -1 else obs[0]
        fr = np.r_[[f0] if a != -1 else [], obs].astype(int)
        uv = ball2d[fr, :2]
        if a != -1 and not np.isfinite(uv[0, 0]):
            uv[0] = cam.project(start_hint)
        p0, v0, rms = fit_flight(cam, fr, uv, fps, start_hint, end_hint,
                                 end_frame=e + 1 if b != -1 else None)
        fl = Flight(int(fr[0]), int(e), p0, v0, rms, a if a != -1 else None, b if b != -1 else None)
        pos = fl.positions(fps)
        L, W = cfg.pool.length, cfg.pool.width
        inside = (pos[:, 0] > -2.5) & (pos[:, 0] < L + 2.5) & (pos[:, 1] > -1.5) & (pos[:, 1] < W + 1.5) & \
            (pos[:, 2] < 8.0)
        # R52 : vitesse impossible en water-polo (> 100 km/h ; record des tirs ≈ 90 km/h) ou vol sous l'eau :
        # vu sur Q2 (vols à 158 et 177 km/h, hauteur négative) = ballon confondu entre deux images
        impossible = fl.speed_kmh > 100.0 or float(np.max(pos[:, 2])) < -0.2
        if rms > 12.0 or not inside.all() or impossible:
            # R39 : vol impossible (sort du bassin, monte à plus de 8 m, ou ne passe pas par les observations) :
            # vu sur Q2 (ballon tricolore), des « vols » partaient à 50 m du bassin et faisaient croire à un
            # ballon suivi la moitié du temps. On garde seulement les observations, posées à hauteur de main,
            # et seulement celles qui tombent dans le bassin.
            for f in obs:
                Xo = cam.backproject_to_height(ball2d[f, :2], cfg.hand_height_m)
                if np.all(np.isfinite(Xo)) and -1.0 < Xo[0] < L + 1.0 and -0.5 < Xo[1] < W + 0.5:
                    ball3d[f] = Xo
                    state[f] = "libre"
            continue
        vmax = np.ptp(ball2d[obs, :2], axis=0).max() if len(obs) > 1 else 0
        if np.max(pos[:, 2]) < 0.25 and vmax < 15:
            # ballon libre posé sur l'eau
            for f in obs:
                ball3d[f] = cam.backproject_to_height(ball2d[f, :2], cfg.ball_radius_m)
            state[s:e + 1] = "libre"
            continue
        pos = np.where(pos[:, 2:3] < 0, np.c_[pos[:, :2], np.zeros(len(pos))], pos)
        ball3d[fl.f_start:fl.f_end + 1] = pos
        state[max(s, fl.f_start):e + 1] = "vol"
        flights.append(fl)
    # R39 : toute observation du ballon sans position (segment trop court pour un vol, vol rejeté…) reçoit sa
    # position vue, à hauteur de main, si elle tombe dans le bassin — avant, ces images comptaient « pas de
    # ballon » alors que le détecteur l'avait vu (contrôle sur planches, Q2)
    L, W = cfg.pool.length, cfg.pool.width
    for f in np.flatnonzero(np.isfinite(ball2d[:, 0]) & ~np.isfinite(ball3d[:, 0])):
        Xo = cam.backproject_to_height(ball2d[f, :2], cfg.hand_height_m)
        if np.all(np.isfinite(Xo)) and -1.0 < Xo[0] < L + 1.0 and -0.5 < Xo[1] < W + 0.5:
            ball3d[f] = Xo
            if state[f] == "inconnu":
                state[f] = "libre"
    # trous courts entre deux positions connues (≤ 0,7 s et ≤ 4 m) : interpolation linéaire, état « estimé »
    known = np.flatnonzero(np.isfinite(ball3d[:, 0]))
    max_gap_f = max(2, int(round(0.7 * fps)))
    for a, b in zip(known[:-1], known[1:]):
        if 1 < b - a <= max_gap_f and np.hypot(*(ball3d[b, :2] - ball3d[a, :2])) <= 4.0:
            w = (np.arange(a + 1, b) - a) / (b - a)
            ball3d[a + 1:b] = ball3d[a] + w[:, None] * (ball3d[b] - ball3d[a])
            for f in range(a + 1, b):
                if state[f] == "inconnu":
                    state[f] = "estime"
    return ball3d, state, flights


def ball_moves(cam, cfg, ball2d, players, fps, flights=(), vmin=4.0, max_gap=3, min_d=3.0, max_d=25.0,
               attach_m=2.0):
    """R52 : mouvements du ballon lus DIRECTEMENT sur sa position (sans passer par la possession) : suite
    d'observations rapprochées où le ballon file à plus de `vmin` m/s sur 3 à 25 m. Vu sur Q2 : la possession
    n'était reconnue que 26 % du temps et les vols reconstruits correspondaient surtout aux coups de sifflet
    (avis de l'utilisatrice) ; ces mouvements directs suivent le jeu (≈ 4,5 par minute sur Q2). La joueuse au
    départ et celle à l'arrivée sont les plus proches (à moins de `attach_m` m). Les vols déjà reconstruits
    (`flights`) ne sont pas dupliqués. Renvoie des Flight (extra["source"] = "mouvement")."""
    n = len(ball2d)
    ok = np.isfinite(ball2d[:, 0])
    idx = np.flatnonzero(ok)
    if len(idx) < 2:
        return []
    Xh = np.full((n, 3), np.nan)
    Xh[ok] = cam.backproject_to_height(ball2d[ok, :2], cfg.hand_height_m)
    segs, cur = [], None
    for a, b in zip(idx[:-1], idx[1:]):
        if b - a > max_gap:
            if cur:
                segs.append(cur)
            cur = None
            continue
        v = float(np.hypot(*(Xh[b, :2] - Xh[a, :2]))) / ((b - a) / fps)
        if vmin < v < 30.0:
            cur = [a, b] if cur is None else [cur[0], b]
        elif cur:
            segs.append(cur)
            cur = None
    if cur:
        segs.append(cur)
    taken = [(fl.f_start, fl.f_end) for fl in flights]
    pids = list(players)

    def nearest(f, xy):
        best = None
        for pid in pids:
            tr = players[pid].get("traj")
            if tr is None:
                continue
            for ff in (f, f - 1, f + 1, f - 2, f + 2):
                if 0 <= ff < len(tr) and np.isfinite(tr[ff, 0]):
                    d = float(np.hypot(tr[ff, 0] - xy[0], tr[ff, 1] - xy[1]))
                    if d <= attach_m and (best is None or d < best[0]):
                        best = (d, pid)
                    break
        return None if best is None else best[1]

    out = []
    for s_, e_ in segs:
        d = float(np.hypot(*(Xh[e_, :2] - Xh[s_, :2])))
        if not (min_d <= d <= max_d):
            continue
        if any(not (e_ < a or s_ > b) for a, b in taken):
            continue
        dur = max((e_ - s_) / fps, 1.0 / fps)
        v0 = np.r_[(Xh[e_, :2] - Xh[s_, :2]) / dur, 0.5 * G * dur]      # retombe à la même hauteur
        a_ = nearest(s_, Xh[s_, :2])
        b_ = nearest(e_, Xh[e_, :2])
        fl = Flight(int(s_), int(e_), np.r_[Xh[s_, :2], cfg.hand_height_m], v0, 0.0, a_, b_)
        fl.extra["source"] = "mouvement"
        out.append(fl)
    return out


def _team_near(players, xy, f, max_d=4.0):
    """R53 : équipe la plus probable autour du ballon quand la joueuse n'est pas identifiée : vote des
    joueuses présentes à moins de `max_d` m, pondéré par 1/distance (la plus proche compte le plus).
    Renvoie (équipe, confiance 0-1) ou (None, 0)."""
    w = {}
    for pid, p in players.items():
        tr = p.get("traj")
        if tr is None or p.get("team") not in ("A", "B"):
            continue
        for ff in (f, f - 1, f + 1, f - 2, f + 2, f - 4, f + 4):
            if 0 <= ff < len(tr) and np.isfinite(tr[ff, 0]):
                d = float(np.hypot(tr[ff, 0] - xy[0], tr[ff, 1] - xy[1]))
                if d <= max_d:
                    w[p["team"]] = w.get(p["team"], 0.0) + 1.0 / max(d, 0.5)
                break
    if not w:
        return None, 0.0
    t = max(w, key=w.get)
    return t, w[t] / sum(w.values())


def _closest_opponent(players, team, xy, f, max_d=1.5):
    """Joueuse de champ de l'équipe adverse la plus proche du point xy à l'image f (ou None au-delà de max_d)."""
    best = None
    for pid, p in players.items():
        if p.get("team") == team or p.get("cls") == "GK":
            continue
        tr = p.get("traj")
        if tr is None or not (0 <= f < len(tr)) or not np.isfinite(tr[f, 0]):
            continue
        d = float(np.hypot(tr[f, 0] - xy[0], tr[f, 1] - xy[1]))
        if d <= max_d and (best is None or d < best[0]):
            best = (d, pid)
    return None if best is None else best[1]


def classify_flights(flights, players, cfg, fps):
    """Passe / interception / tir (+ cadré).

    Tir = vol lancé vers le but ATTAQUÉ par l'équipe de la tireuse, qui se termine à moins
    de 2,5 m de ce but dans l'axe (ou dans les mains de la gardienne adverse)."""
    L, W, gw = cfg.pool.length, cfg.pool.width, cfg.pool.goal_width
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    events = []
    for fl in flights:
        pos = fl.positions(fps)
        ta = players[fl.from_player]["team"] if fl.from_player is not None else None
        tb = players[fl.to_player]["team"] if fl.to_player is not None else None
        # R53 : joueuse non identifiée -> au moins l'équipe, par les joueuses présentes autour du ballon
        team_src = "joueuse"
        if ta is None:
            ta, c = _team_near(players, pos[0, :2], fl.f_start)
            team_src = "voisinage" if ta is not None and c >= 0.6 else None
            if team_src is None:
                ta = None
        if tb is None:
            tb_, c = _team_near(players, pos[-1, :2], fl.f_end)
            tb = tb_ if c >= 0.6 else None
        kind = "vol"
        on_target = False
        is_shot = False
        from_gk = fl.from_player is not None and players[fl.from_player]["cls"] == "GK"
        if ta is not None and not from_gk:
            gx = L if left_def[ta] else 0.0          # but attaqué
            d0, d1 = abs(pos[0, 0] - gx), abs(pos[-1, 0] - gx)
            to_gk = fl.to_player is not None and players[fl.to_player]["cls"] == "GK" and tb != ta
            # R52 : un tir hors cadre finit à côté des poteaux : jusqu'à 4 m de part et d'autre, si la balle va vite
            centred = abs(pos[-1, 1] - W / 2) < gw / 2 + (4.0 if fl.speed_kmh >= 30 else 1.5)
            if d1 < d0 - 1.0 and ((d1 < 2.5 and centred) or to_gk):
                is_shot = True
                # point de passage au plan du but (extrapolé si la gardienne a capté avant)
                vx = fl.v0[0]
                if abs(vx) > 0.5:
                    tt = (gx - fl.p0[0]) / vx
                    if tt > 0:
                        Pg = simulate(fl.p0, fl.v0, [tt])[0]
                        on_target = abs(Pg[1] - W / 2) < gw / 2 and 0 <= Pg[2] < cfg.pool.goal_height + 0.1
        issue = None
        blocker = None
        if not is_shot and ta is not None and not from_gk and fl.speed_kmh >= 35:
            # R52 : tir CONTRÉ — balle frappée fort vers le but attaqué, arrêtée net bien avant (à > 2,5 m du but)
            # au contact d'une défenseuse de champ adverse
            gx = L if left_def[ta] else 0.0
            d0, d1 = abs(pos[0, 0] - gx), abs(pos[-1, 0] - gx)
            toward = (fl.v0[0] > 0) == (gx > pos[0, 0])
            if toward and d0 < 12.0 and d1 >= 2.5:
                blocker = _closest_opponent(players, ta, pos[-1, :2], fl.f_end, max_d=1.5)
                if blocker is not None:
                    is_shot = True
                    issue = "contré"
        if is_shot:
            kind = "tir"
            if issue is None:
                gx = L if left_def[ta] else 0.0
                past = (pos[-1, 0] - gx) * (1 if gx > L / 2 else -1) > 0.1      # au-delà de la ligne de but
                in_mouth = abs(pos[-1, 1] - W / 2) < gw / 2
                to_gk = fl.to_player is not None and players[fl.to_player]["cls"] == "GK" and tb != ta
                if to_gk:
                    issue = "arrêt"              # captée par la gardienne adverse : cadrée par définition
                    on_target = True
                elif not on_target:
                    issue = "hors cadre"
                elif past and in_mouth:
                    issue = "but"
                else:
                    issue = "cadré (issue à vérifier)"
        elif ta is not None and tb is not None:
            kind = "passe" if ta == tb else "perte/interception"
        fl.kind = kind
        horiz = float(np.hypot(*(pos[-1, :2] - pos[0, :2])))
        events.append({
            "type": kind, "frame_debut": fl.f_start, "frame_fin": fl.f_end,
            "t_debut_s": round(fl.f_start / fps, 2), "duree_s": round((fl.f_end - fl.f_start) / fps, 2),
            "de": fl.from_player, "vers": fl.to_player, "equipe": ta,
            "distance_m": round(horiz, 1), "hauteur_max_m": round(float(pos[:, 2].max()), 2),
            "vitesse_kmh": round(fl.speed_kmh, 1), "cadre": bool(on_target) if kind == "tir" else None,
            "issue": issue, "contre_par": blocker, "equipe_par": team_src if ta is not None else None,
            "distance_tir_m": round(float(abs(pos[0, 0] - (L if left_def[ta] else 0.0))), 1) if kind == "tir" and ta else None,
            "statut": "candidat à vérifier",
            "erreur_reproj_px": round(fl.rms_px, 1), "source": fl.extra.get("source", "vol ajusté"),
        })
    return events
