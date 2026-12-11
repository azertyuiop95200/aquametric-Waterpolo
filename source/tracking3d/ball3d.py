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
def track_ball_2d(ball_dets_per_frame, fps):
    """Choisit au plus un candidat ballon par image -> tableau (n,3) u,v,r (NaN si absent)."""
    n = len(ball_dets_per_frame)
    out = np.full((n, 3), np.nan)
    last, vel, gap = None, np.zeros(2), 99
    rej = []   # P2-318 : meilleurs candidats rejetés (hors fenêtre) des images précédentes, (f, u, v, r)
    for f, cands in enumerate(ball_dets_per_frame):
        if not cands:
            gap += 1
            rej = []
            continue
        if last is not None and gap < int(1.5 * fps):
            pred = last + vel * gap
            gate = 70 + 25 * gap
            d = [np.hypot(c.u - pred[0], c.v - pred[1]) for c in cands]
            j = int(np.argmin(d))
            if d[j] > gate:
                # P2-318 : ballon réapparu ailleurs (sorti du champ, caché puis revu, passe non détectée) : s'il est
                # revu au même endroit (± 40 px par image) sur 3 images consécutives, on le reprend et on remplit les 2
                # images précédentes. Avant : ces images restaient sans ballon (reprise seulement après 5 rejets).
                k = int(np.argmax([c.score for c in cands]))
                c = cands[k]
                chain = rej[-2:]
                if (len(chain) == 2 and chain[0][0] == f - 2 and chain[1][0] == f - 1
                        and np.hypot(chain[1][1] - chain[0][1], chain[1][2] - chain[0][2]) < 40
                        and np.hypot(c.u - chain[1][1], c.v - chain[1][2]) < 40):
                    for (fb, ub, vb, rb) in chain:
                        out[fb] = (ub, vb, rb)
                    p = np.array([c.u, c.v])
                    vel = (p - np.array(chain[0][1:3])) / 2
                    last, gap, rej = p, 1, []
                    out[f] = (c.u, c.v, c.r_px)
                    continue
                rej.append((f, c.u, c.v, c.r_px))
                if gap < 6:
                    gap += 1
                    continue
                j = int(np.argmax([c.score for c in cands]))
        else:
            j = int(np.argmax([c.score for c in cands]))
        c = cands[j]
        rej = []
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


BLOCK_MIN_KMH = 45.0       # P2-317 : vitesse minimale d'un tir contré (passes appuyées ~25-40 km/h, tirs 50-90)
BLOCK_MAX_DIST_M = 13.0    # P2-317 : distance maximale au but attaqué au lâcher pour un tir contré
PICKUP_RADIUS_M = 3.0      # P2-315 : ballon ramassé sur l'eau à moins de 3 m de son point d'arrivée
INIT_RANGE_M = (2.0, 45.0)   # distance caméra -> ballon plausible pour l'initialisation d'un vol


def _init_point(cam, uv, z=0.5):
    """Point de départ de l'ajustement sur le rayon du pixel : intersection avec le plan Z = z si elle est devant la
    caméra à une distance plausible ; sinon (ballon vu au-dessus de l'horizon de ce plan, caméra basse) le point du
    rayon à hauteur de caméra n'existe pas et l'intersection « trouvée » est DERRIÈRE la caméra (P1-192 : vol ajusté
    à 50-80 m du vrai) -> point du même rayon à la distance de l'intersection valable la plus proche, bornée."""
    C, d = cam.ray(uv)
    X = cam.backproject_to_height(uv, z)
    s = float(np.dot(X - C, d)) if np.all(np.isfinite(X)) else -1.0
    if INIT_RANGE_M[0] <= s <= INIT_RANGE_M[1]:
        return X
    return C + d * float(np.clip(s if s > 0 else 15.0, *INIT_RANGE_M))


def fit_flight(cam, frames, uv, fps, start_hint=None, end_hint=None, end_frame=None):
    """frames (k,), uv (k,2). Retourne (p0, v0, rms_px) ; t=0 à frames[0]."""
    f0 = frames[0]
    ts = (np.asarray(frames) - f0) / fps
    # initialisation : positions au sol à hauteur de main
    X0 = _init_point(cam, uv[0]) if start_hint is None else start_hint
    X1 = _init_point(cam, uv[-1])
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
    def nearest(f):
        Xh = cam.backproject_to_height(ball2d[f, :2], cfg.hand_height_m)
        d = np.hypot(P[:, f, 0] - Xh[0], P[:, f, 1] - Xh[1])
        # proximité image : le ballon tenu reste collé à la tête (quelques rayons de bonnet)
        dpx = np.hypot(PX[:, f, 0] - ball2d[f, 0], PX[:, f, 1] - ball2d[f, 1])
        rcap = np.where(np.isfinite(PX[:, f, 2]), PX[:, f, 2], 10)
        ok = (d < cfg.possession_radius_m) & ((dpx < 5.0 * rcap) | ~np.isfinite(dpx))
        d = np.where(ok & np.isfinite(d), d, np.inf)
        return pids[int(np.argmin(d))] if np.isfinite(d.min()) else -1

    for f in range(n):
        if not np.isfinite(ball2d[f, 0]) or fast[f]:
            continue
        holder[f] = nearest(f)
    # P2-314 : la fenêtre de vitesse regarde 2 images en avant -> la possession s'arrêtait 1-2 images AVANT le lâcher
    # (et reprenait 1 image après la réception) : le vol ajusté commençait ballon encore en main (erreur de
    # reprojection 13-28 px au lieu de < 1 px, vitesse surestimée de 3-9 %, point de lâcher sous l'eau). On prolonge
    # chaque possession sur les images « rapides » voisines tant que le ballon n'a pas bougé vite DEPUIS l'image
    # précédente (lâcher) / JUSQU'À l'image suivante (réception) et reste au contact de la même joueuse.
    slow = np.isfinite(sp) & (sp <= 4.0)
    for f in range(1, n):                       # en avant : jusqu'au lâcher
        if holder[f] < 0 and holder[f - 1] >= 0 and fast[f] and slow[f] and nearest(f) == holder[f - 1]:
            holder[f] = holder[f - 1]
    for f in range(n - 2, -1, -1):              # en arrière : depuis la réception
        if (holder[f] < 0 and holder[f + 1] >= 0 and fast[f] and slow[f + 1] and np.isfinite(ball2d[f, 0])
                and nearest(f) == holder[f + 1]):
            holder[f] = holder[f + 1]
    # lissage : on comble les trous courts, on supprime les possessions trop brèves
    gap, min_len = possession_smoothing(fps)
    holder = _fill_short_gaps(holder, max_gap=gap)
    holder = _remove_short_runs(holder, min_len=min_len)
    return holder


def possession_smoothing(fps):
    """(trou comblé max, possession min) en IMAGES pour la cadence d'analyse ``fps``.

    Réglés à l'origine pour 25-30 i/s (2 et 3 images ≈ 0,07 s et 0,1 s) ; exprimés en durée pour qu'une analyse à
    60 i/s (``analysis_fps`` = 0) ne divise pas par deux la tolérance (trous de 0,07 s comblés, pas de 0,03 s).
    Identiques à l'ancien réglage à 25 et 30 i/s."""
    fps = float(fps or 30.0)
    return max(2, int(round(0.07 * fps))), max(3, int(round(0.1 * fps)))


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
        b = holder[e + 1] if e + 1 < n else -1
        rest_span = _trailing_rest(cam, cfg, ball2d, obs, fps)
        landed = rest_span[0] if rest_span is not None else None
        trailing = rest_span is not None and rest_span[1] == obs[-1]
        pickup = (b, e + 1) if trailing and b != -1 else None
        if rest_span is not None and not trailing:
            # P2-316 : le ballon repart après sa période immobile (ramassé hors du champ, poussé, fausse détection) :
            # la suite est un segment à part, jamais rattachée au vol qui l'a amené sur l'eau.
            after = obs[obs > rest_span[1]]
            segments.append((int(after[0]), int(e)))
            b = -1
            e = int(rest_span[1])
            obs = obs[obs <= e]
        if landed is not None:
            # P2-312 : passe ou tir retombé sur l'eau, ballon immobile puis ramassé : la fin immobile est « libre »,
            # le vol s'arrête à l'arrivée sur l'eau et n'a PAS de receveuse (banc P2-305 : l'ajustement d'un seul vol
            # jusqu'à la joueuse qui ramasse le ballon donnait une trajectoire fausse de 10 à 20 m).
            # P2-316 : l'image d'arrivée montre le ballon DÉJÀ posé sur l'eau ; elle n'entre plus dans l'ajustement du
            # vol (avant : le vol balistique était prolongé d'une image au-delà du point d'arrivée, ~1 m trop loin —
            # un tir retombé à 3,5 m du but devenait un tir « cadré » à 2,4 m).
            rest = obs[obs >= landed]
            ball3d[rest] = cam.backproject_to_height(ball2d[rest, :2], cfg.ball_radius_m)
            state[landed:e + 1] = "libre"
            obs = obs[obs < landed]
            e, b = (int(obs[-1]) if len(obs) else int(landed)), -1
        if len(obs) < cfg.min_flight_frames:
            continue
        a = holder[s - 1] if s > 0 else -1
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
        if landed is not None:
            fl.extra["pose_sur_l_eau"] = True
        pos = fl.positions(fps)
        vmax = np.ptp(ball2d[obs, :2], axis=0).max() if len(obs) > 1 else 0
        if np.max(pos[:, 2]) < 0.25 and vmax < 15:
            # ballon libre posé sur l'eau
            for f in obs:
                ball3d[f] = cam.backproject_to_height(ball2d[f, :2], cfg.ball_radius_m)
            state[s:e + 1] = "libre"
            continue
        pos = np.where(pos[:, 2:3] < 0, np.c_[pos[:, :2], np.zeros(len(pos))], pos)
        if pickup is not None:
            # P2-315 : ballon retombé sur l'eau puis ramassé par une joueuse PRÈS du point d'arrivée (passe « mouillée »
            # ou ballon perdu) : la joueuse qui le ramasse est notée, sans en faire une receveuse du vol.
            xy = np.asarray(players[pickup[0]]["traj"][min(pickup[1], n - 1)], float)[:2]
            if np.all(np.isfinite(xy)) and float(np.hypot(*(xy - pos[-1, :2]))) <= PICKUP_RADIUS_M:
                fl.extra["ramasse_par"], fl.extra["ramasse_frame"] = int(pickup[0]), int(pickup[1])
        ball3d[fl.f_start:fl.f_end + 1] = pos
        state[max(s, fl.f_start):e + 1] = "vol"
        flights.append(fl)
    return ball3d, state, flights


def _trailing_rest(cam, cfg, ball2d, obs, fps, radius_m=0.35, min_s=0.5):
    """Arrivée sur l'eau d'un segment sans possession : ``(image d'arrivée, dernière image immobile)`` pour la PREMIÈRE
    période où le ballon reste IMMOBILE (toutes ses positions au niveau de l'eau à moins de ``radius_m`` — ou de
    2 pixels au sol si c'est plus — de leur médiane, pendant au moins ``min_s`` s) après un ballon en mouvement ;
    None sinon (P2-312). Le rayon absorbe le bruit de détection d'un ballon lointain (1 px ~ 0,1 m) ; une joueuse qui
    garde le ballon en nageant le déplace plus.

    P2-316 : la période immobile n'est plus forcément à la FIN du segment (avant : un tir arrêté sur l'eau devant le
    but, puis ballon ramassé hors du champ ou une seule fausse détection après : tout le segment ajusté comme un vol
    de 3,5 s, 65 m, 178 km/h, et le tir devenu une « perte »)."""
    min_n = max(3, int(round(min_s * fps)))
    if len(obs) < min_n + 2:
        return None
    Xw = cam.backproject_to_height(ball2d[obs, :2], cfg.ball_radius_m)[:, :2]
    for j in range(2, len(obs) - min_n + 1):
        if not np.all(np.isfinite(Xw[j:j + min_n])):
            continue
        uv = ball2d[obs[j], :2]
        px = cam.backproject_to_height(uv + [2.0, 0.0], cfg.ball_radius_m)[:2]
        py = cam.backproject_to_height(uv + [0.0, 2.0], cfg.ball_radius_m)[:2]
        R = max(radius_m, float(np.hypot(*(px - Xw[j]))), float(np.hypot(*(py - Xw[j]))))
        m = j
        while m + 1 < len(obs) and np.isfinite(Xw[m + 1, 0]):
            win = Xw[j:m + 2]
            if np.hypot(*(win - np.median(win, axis=0)).T).max() > R:
                break
            m += 1
        if m - j + 1 < min_n:
            continue
        med = np.median(Xw[j:m + 1], axis=0)
        # il faut un vrai mouvement juste avant (sinon : pas un vol, ou pas la première image immobile)
        if not np.isfinite(Xw[j - 1, 0]) or float(np.hypot(*(Xw[j - 1] - med))) <= R:
            continue
        return int(obs[j]), int(obs[m])
    return None


def goal_plane_crossing(p0, v0, gx, max_t=3.0, step=0.01):
    """P2-319 : instant et point où la trajectoire (gravité + traînée) traverse le plan du but ``x = gx``.

    Avant : instant estimé ``(gx - x0) / vx0`` à vitesse horizontale CONSTANTE. Avec la traînée de l'air, un tir de
    17 m à ~70 km/h arrive au plan du but ~0,15 s plus tard : le point extrapolé était pris trop tôt, encore en
    montée/au sommet (≈ 1,4 m au lieu de 0,55 m), et un tir dans la lucarne basse sortait « non cadré ».
    Renvoie (t, point) ou None si le plan n'est pas atteint dans ``max_t`` secondes (ou si le vol s'en éloigne)."""
    p0 = np.asarray(p0, float)
    side0 = p0[0] - gx
    if abs(side0) < 1e-9 or float(v0[0]) * side0 >= 0:
        return None
    ts = np.arange(step, max_t + step / 2, step)
    path = simulate(p0, v0, ts)
    side = path[:, 0] - gx
    idx = np.flatnonzero(np.sign(side) != np.sign(side0))
    if not len(idx):
        return None
    j = int(idx[0])
    a_t, a_p = (0.0, p0) if j == 0 else (float(ts[j - 1]), path[j - 1])
    b_t, b_p = float(ts[j]), path[j]
    da, db = a_p[0] - gx, b_p[0] - gx
    w = da / (da - db) if da != db else 1.0
    return a_t + w * (b_t - a_t), a_p + w * (b_p - a_p)


def _is_blocked_shot(fl, pos, team, left_def, swapped, cfg, fps):
    """P2-317 : vol capté par une défenseuse de CHAMP adverse alors qu'il allait au but = tir contré.

    Avant : toujours « perte/interception » (tirs sous-comptés, contres comptés comme pertes de balle). Critères
    stricts (sinon reste une interception) : lâcher à ≤ 13 m du but attaqué, vol qui s'en rapproche, ≥ 45 km/h, et la
    trajectoire prolongée (gravité + traînée) traverse le plan du but dans le cadre élargi de 0,5 m, avant de
    toucher l'eau. Une passe appuyée vers la pointe peut en théorie remplir ces critères : l'événement reste un
    candidat à vérifier comme tous ceux du suivi."""
    L, W, gw = cfg.pool.length, cfg.pool.width, cfg.pool.goal_width
    sw = swapped is not None and 0 <= fl.f_start < len(swapped) and bool(swapped[fl.f_start])
    gx = L if left_def[team] != sw else 0.0
    d0, d1 = abs(pos[0, 0] - gx), abs(pos[-1, 0] - gx)
    vx = float(fl.v0[0])
    if d0 > BLOCK_MAX_DIST_M or d1 >= d0 or fl.speed_kmh < BLOCK_MIN_KMH or abs(vx) < 0.5:
        return False
    cross = goal_plane_crossing(fl.p0, fl.v0, gx, max_t=2.0)
    if cross is None:
        return False
    tt = cross[0]
    ts = np.linspace(0.0, tt, 25)
    path = simulate(fl.p0, fl.v0, ts)
    if (path[:, 2] < 0).any():          # retombe dans l'eau avant le but : pas un tir
        return False
    Pg = path[-1]
    return bool(abs(Pg[1] - W / 2) < gw / 2 + 0.5 and Pg[2] < cfg.pool.goal_height + 0.5)


def classify_flights(flights, players, cfg, fps, swapped=None):
    """Passe / interception / tir (+ cadré).

    ``swapped`` (booléen par image analysée, facultatif) : côtés inversés après la mi-temps. P1-197 : sans lui, le but
    attaqué restait celui de la 1re mi-temps — en 2e mi-temps les vrais tirs n'étaient plus reconnus.

    Tir = vol lancé vers le but ATTAQUÉ par l'équipe de la tireuse, qui se termine à moins
    de 2,5 m de ce but dans l'axe (ou dans les mains de la gardienne adverse)."""
    L, W, gw = cfg.pool.length, cfg.pool.width, cfg.pool.goal_width
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    events = []
    for fl in flights:
        pos = fl.positions(fps)
        ta = players[fl.from_player]["team"] if fl.from_player is not None else None
        tb = players[fl.to_player]["team"] if fl.to_player is not None else None
        kind = "vol"
        on_target = False
        is_shot = False
        # P2-313 : rattrapé par une coéquipière = passe (ex. passe à la pointe postée à 2 m du but adverse), jamais un tir
        if ta is not None and tb != ta and players[fl.from_player]["cls"] != "GK":
            sw = swapped is not None and 0 <= fl.f_start < len(swapped) and bool(swapped[fl.f_start])
            gx = L if left_def[ta] != sw else 0.0    # but attaqué (inversé après la mi-temps)
            d0, d1 = abs(pos[0, 0] - gx), abs(pos[-1, 0] - gx)
            to_gk = fl.to_player is not None and players[fl.to_player]["cls"] == "GK" and tb != ta
            centred = abs(pos[-1, 1] - W / 2) < gw / 2 + 1.5
            if d1 < d0 - 1.0 and ((d1 < 2.5 and centred) or to_gk):
                is_shot = True
                # point de passage au plan du but (extrapolé si la gardienne a capté avant)
                vx = fl.v0[0]
                if abs(vx) > 0.5:
                    cross = goal_plane_crossing(fl.p0, fl.v0, gx)     # P2-319 : traînée comprise
                    tt = cross[0] if cross is not None else -1.0
                    # P2-316 : ballon retombé sur l'eau AVANT le plan du but : jamais cadré (l'extrapolation n'a de
                    # sens que si le vol atteint le but ou finit dans les mains de la gardienne)
                    short = fl.extra.get("pose_sur_l_eau") and tt > (fl.f_end - fl.f_start + 1) / fps
                    if tt > 0 and not short:
                        Pg = cross[1]
                        on_target = abs(Pg[1] - W / 2) < gw / 2 and 0 <= Pg[2] < cfg.pool.goal_height + 0.1
        blocked = False
        if (not is_shot and ta is not None and fl.to_player is not None and tb is not None and tb != ta
                and players[fl.to_player]["cls"] != "GK" and players[fl.from_player]["cls"] != "GK"):
            blocked = _is_blocked_shot(fl, pos, ta, left_def, swapped, cfg, fps)
            is_shot = blocked
        picked = fl.extra.get("ramasse_par") if fl.to_player is None and not is_shot else None
        if picked is not None and ta is not None:
            # P2-315 : vol retombé sur l'eau puis ramassé près du point d'arrivée — par une coéquipière = passe
            # (« mouillée », courante au water-polo), par une adversaire = ballon perdu. Avant : « vol » sans suite,
            # les pertes de balle sur passe dans l'eau n'étaient jamais comptées.
            tb = players[picked]["team"]
        if is_shot:
            kind = "tir"
        elif ta is not None and tb is not None:
            kind = "passe" if ta == tb else "perte/interception"
        fl.kind = kind
        horiz = float(np.hypot(*(pos[-1, :2] - pos[0, :2])))
        events.append({
            "type": kind, "frame_debut": fl.f_start, "frame_fin": fl.f_end,
            "t_debut_s": round(fl.f_start / fps, 2), "duree_s": round((fl.f_end - fl.f_start) / fps, 2),
            "de": fl.from_player, "vers": fl.to_player if picked is None or kind == "tir" else picked, "equipe": ta,
            "distance_m": round(horiz, 1), "hauteur_max_m": round(float(pos[:, 2].max()), 2),
            "vitesse_kmh": round(fl.speed_kmh, 1), "cadre": (bool(on_target) and not blocked) if kind == "tir" else None,
            "erreur_reproj_px": round(fl.rms_px, 1),
            "ramasse_sur_l_eau": picked is not None and kind != "tir",
            # P2-317 : tir arrêté par une défenseuse de champ (« vers » = elle) — candidat à vérifier, jamais cadré
            "contre": blocked,
        })
    return events
