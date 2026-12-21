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
    rej = []   # P2-318 : meilleurs candidats rejetés (hors fenêtre) des images précédentes, (f, u, v, r)
    for f, cands in enumerate(ball_dets_per_frame):
        if not cands:
            gap += 1
            rej = []
            continue
        strong = [c for c in cands if start_min is None or c.score >= start_min]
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
                if (strong and len(chain) == 2 and chain[0][0] == f - 2 and chain[1][0] == f - 1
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
        rb = self.extra.get("rebond")
        if rb:
            return simulate_bounce(self.p0, self.v0, ts, rb["e"], rb["k"], rb["z_eau"])
        return simulate(self.p0, self.v0, ts)

    def catch_point(self, fps):
        """P2-322 : position du ballon à l'image de RÉCEPTION (``f_end + 1``, première image tenue par la receveuse,
        à laquelle l'ajustement est déjà contraint). Les positions du vol s'arrêtent une image avant : à 10 i/s la
        distance d'une passe perdait jusqu'à 0,1 s de vol (0,5 à 2 m)."""
        t = (self.f_end + 1 - self.f_start) / fps
        rb = self.extra.get("rebond")
        if rb:
            return simulate_bounce(self.p0, self.v0, [t], rb["e"], rb["k"], rb["z_eau"])[0]
        return simulate(self.p0, self.v0, [t])[0]

    def goal_crossing(self, gx, max_t=3.0):
        """Passage au plan du but ``x = gx`` (P2-320 : après le rebond sur l'eau s'il a lieu avant le but)."""
        rb = self.extra.get("rebond")
        if not rb:
            return goal_plane_crossing(self.p0, self.v0, gx, max_t)
        cross = goal_plane_crossing(self.p0, self.v0, gx, max_t)
        if cross is not None and cross[0] <= rb["t_s"]:
            return cross
        b = bounce_state(self.p0, self.v0, rb["e"], rb["k"], rb["z_eau"], rb["t_s"] + 0.05)
        if b is None:
            return cross
        tb, pb, vb = b
        c2 = goal_plane_crossing(pb, vb, gx, max(0.1, max_t - tb))
        return None if c2 is None else (tb + c2[0], c2[1])


BOUNCE_MIN_RMS_PX = 2.0     # P2-320 : un vol ajusté à moins de 2 px n'est jamais remis en cause
BOUNCE_GAIN = 0.5           # P2-320 : le modèle avec rebond doit au moins diviser l'erreur par 2
BOUNCE_MIN_VZ = 1.5         # P2-320 : vitesse verticale minimale à l'impact (m/s) — sinon le ballon glisse
BOUNCE_E = (0.15, 0.9)      # P2-320 : restitution verticale plausible sur l'eau
BOUNCE_K = (0.4, 1.0)       # P2-320 : part de la vitesse horizontale gardée au rebond


def bounce_state(p0, v0, e, k, z_water, t_max, step=0.004):
    """P2-320 : premier impact sur l'eau (centre du ballon à ``z_water`` en descendant) avant ``t_max`` :
    ``(t, point, vitesse après rebond)`` ; None si le ballon n'y arrive pas."""
    p0 = np.asarray(p0, float)
    if p0[2] <= z_water:
        return None
    ts = np.arange(step, t_max + step / 2, step)
    if not len(ts):
        return None
    path = simulate(p0, v0, ts)
    idx = np.flatnonzero(path[:, 2] <= z_water)
    if not len(idx):
        return None
    j = int(idx[0])
    a_t, a_p = (0.0, p0) if j == 0 else (float(ts[j - 1]), path[j - 1])
    b_t, b_p = float(ts[j]), path[j]
    w = (a_p[2] - z_water) / (a_p[2] - b_p[2]) if a_p[2] != b_p[2] else 1.0
    tb = a_t + w * (b_t - a_t)
    q = simulate(p0, v0, [tb - 1e-3, tb])
    vin = (q[1] - q[0]) / 1e-3
    pb = np.r_[q[1][:2], z_water]
    return tb, pb, np.array([vin[0] * k, vin[1] * k, -vin[2] * e])


def simulate_bounce(p0, v0, ts, e, k, z_water, drag=DRAG_K):
    """P2-320 : comme ``simulate`` avec UN rebond sur l'eau (tir « à la rebondie », passe rebondie)."""
    ts = np.asarray(ts, float)
    b = bounce_state(p0, v0, e, k, z_water, float(ts.max()) if len(ts) else 0.0) if len(ts) else None
    if b is None:
        return simulate(p0, v0, ts, drag)
    tb, pb, vb = b
    out = np.empty((len(ts), 3))
    m = ts <= tb
    if m.any():
        out[m] = simulate(p0, v0, ts[m], drag)
    if (~m).any():
        out[~m] = simulate(pb, vb, ts[~m] - tb, drag)
    return out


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


def fit_flight_bounce(cam, frames, uv, fps, z_water, inits, start_hint=None, end_hint=None, end_frame=None):
    """P2-320 : ajustement d'un vol avec UN rebond sur l'eau (paramètres : départ, vitesse, restitution verticale ``e``,
    part de vitesse horizontale gardée ``k``). ``inits`` : liste de (p0, v0) de départ. Retourne
    (p0, v0, e, k, rms_px) du meilleur ajustement, ou None."""
    f0 = frames[0]
    ts = (np.asarray(frames) - f0) / fps
    lo = np.r_[[-np.inf] * 6, BOUNCE_E[0], BOUNCE_K[0]]
    hi = np.r_[[np.inf] * 6, BOUNCE_E[1], BOUNCE_K[1]]

    def resid(x):
        P = simulate_bounce(x[:3], x[3:6], ts, x[6], x[7], z_water)
        with np.errstate(invalid="ignore", over="ignore"):
            r = np.nan_to_num((cam.project(P) - uv).ravel(), nan=1e4, posinf=1e4, neginf=-1e4)
        extra = []
        if start_hint is not None:
            extra.append((x[:3] - start_hint) / 0.6 * 3)
        if end_hint is not None and end_frame is not None:
            Pe = simulate_bounce(x[:3], x[3:6], [(end_frame - f0) / fps], x[6], x[7], z_water)[0]
            extra.append((Pe - end_hint) / 0.8 * 3)
        extra.append([min(0, x[2]) * 50])
        return np.concatenate([r] + [np.ravel(e) for e in extra])

    best = None
    for p0, v0 in inits:
        x0 = np.r_[p0, v0, 0.5, 0.8]
        try:
            res = least_squares(resid, x0, bounds=(lo, hi), loss="soft_l1", f_scale=3.0, max_nfev=80, xtol=1e-6)
        except ValueError:
            continue
        P = simulate_bounce(res.x[:3], res.x[3:6], ts, res.x[6], res.x[7], z_water)
        rms = float(np.sqrt(np.mean(np.sum((cam.project(P) - uv) ** 2, 1))))
        if np.isfinite(rms) and (best is None or rms < best[-1]):
            best = (res.x[:3], res.x[3:6], float(res.x[6]), float(res.x[7]), rms)
    return best


def _try_bounce(cam, cfg, fr, uv, fps, p0, v0, rms, start_hint, end_hint, end_frame):
    """P2-320 : tir « à la rebondie » / passe rebondie. Un seul arc balistique ajusté à travers un rebond sur l'eau
    donnait une erreur de 6 à 12 px, un vol trop rapide (≈ 80 km/h au lieu de 65) et un passage au plan du but sous
    l'eau : 3 tirs à la rebondie dans le but sur 3 comptés « non cadrés » (banc P2-305). Le modèle avec rebond n'est
    retenu que s'il divise l'erreur au moins par 2, si l'impact tombe ENTRE deux observations (au moins une après)
    et s'il est franc (vitesse verticale ≥ 1,5 m/s). Renvoie (p0, v0, rms, extra) ou None."""
    if rms < BOUNCE_MIN_RMS_PX or len(fr) < 5:
        return None
    inits = [(p0, v0)]
    for m in (1, 2, 3):
        if len(fr) - m >= 3:
            q0, w0, _ = fit_flight(cam, fr[:-m], uv[:-m], fps, start_hint)
            inits.append((q0, w0))
    z = cfg.ball_radius_m
    best = fit_flight_bounce(cam, fr, uv, fps, z, inits, start_hint, end_hint, end_frame)
    if best is None:
        return None
    q0, w0, e, k, rms_b = best
    if rms_b > BOUNCE_GAIN * rms:
        return None
    T = (fr[-1] - fr[0]) / fps
    b = bounce_state(q0, w0, e, k, z, T)
    if b is None:
        return None
    tb = b[0]
    t_obs = (np.asarray(fr) - fr[0]) / fps
    if not (t_obs[1] < tb < t_obs[-1]):
        return None
    vin_z = (b[2][2] / e) if e > 0 else 0.0
    if abs(vin_z) < BOUNCE_MIN_VZ:
        return None
    extra = {"rebond": {"e": round(e, 3), "k": round(k, 3), "z_eau": z, "t_s": float(tb),
                        "point": [round(float(c), 2) for c in b[1]]},
             "rebond_frame": int(round(fr[0] + tb * fps)), "rms_sans_rebond_px": round(rms, 1)}
    return q0, w0, rms_b, extra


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
        # R52 : le test « près de la tête à l'image » comparait le ballon (caméra VIRTUELLE, fixe) aux bonnets
        # (pixels de l'image réelle, caméra qui tourne) : faux dès que la caméra bouge -> possession rejetée
        # (12 % du temps sur Q2). On ne garde que la distance au sol, avec une marge pour le bras tendu.
        if getattr(cfg, "profil", "site") == "local":
            ok = d < max(cfg.possession_radius_m, 1.8)
        else:      # ``players`` ramenées dans la caméra du ballon par l'appelant (P2-311)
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
    holder = _trim_moving_edges(holder, Xh_all, P, pids, fps)
    # lissage : on comble les trous courts, on supprime les possessions trop brèves
    gap, min_len = possession_smoothing(fps)
    holder = _fill_short_gaps(holder, max_gap=gap)
    holder = _remove_short_runs(holder, min_len=min_len)
    return holder


HELD_REL_SPEED_MS = 2.5    # P2-322 : vitesse max du ballon PAR RAPPORT à la joueuse qui le tient (m/s, à hauteur de main)


def _trim_moving_edges(holder, Xh, P, pids, fps, thr=HELD_REL_SPEED_MS, max_s=0.5):
    """P2-322 : un ballon TENU se déplace avec la joueuse (vecteur ballon − joueuse presque constant) ; un ballon qui
    vient d'être lâché (passe lente) ou qui arrive vers elle s'en éloigne / s'en approche vite, même si sa vitesse
    absolue reste sous le seuil « rapide » (4 m/s). Avant (banc, passe de 4 m à 10 i/s) : la possession de la
    passeuse durait 2 images après le lâcher -> vol ajusté à partir d'un lâcher trop tardif (35 km/h au lieu de 21).
    On retire, aux DEUX BOUTS de chaque possession seulement, les images où la vitesse relative dépasse ``thr``
    (mesurée sur ~0,1 s pour ne pas réagir au bruit de détection à 25–30 i/s), au plus ``max_s`` secondes et jamais
    toute la possession. Limite : un ballon qui monte vers la caméra peut rester, rétroprojeté à hauteur de main,
    au contact de la passeuse (1 image de retard possible) ; candidat à vérifier comme tout le suivi."""
    h = holder.copy()
    n = len(h)
    idx = {p: i for i, p in enumerate(pids)}
    d = max(1, int(round(0.1 * fps)))
    cap = max(1, int(round(max_s * fps)))
    _, min_len = possession_smoothing(fps)

    def rel_speed(pid, f0, f1):
        if f0 < 0 or f1 >= n:
            return np.nan
        k = idx[pid]
        r0, r1 = Xh[f0, :2] - P[k, f0], Xh[f1, :2] - P[k, f1]
        return float(np.hypot(*(r1 - r0))) * fps / (f1 - f0)

    for s, e, v in _runs(holder):
        if v == -1 or v not in idx:
            continue
        a, b = s, e
        while a - s < cap and b - a + 1 > min_len and rel_speed(v, a, a + d) > thr and a + d <= b:
            a += 1
        while e - b < cap and b - a + 1 > min_len and rel_speed(v, b - d, b) > thr and b - d >= a:
            b -= 1
        h[s:a] = -1
        h[b + 1:e + 1] = -1
    return h


def possession_smoothing(fps):
    """(trou comblé max, possession min) en IMAGES pour la cadence d'analyse ``fps``.

    Réglés à l'origine pour 25-30 i/s (2 et 3 images ≈ 0,07 s et 0,1 s) ; exprimés en durée pour qu'une analyse à
    60 i/s (``analysis_fps`` = 0) ne divise pas par deux la tolérance (trous de 0,07 s comblés, pas de 0,03 s).
    Identiques à l'ancien réglage à 25 et 30 i/s."""
    fps = float(fps or 30.0)
    return max(2, int(round(0.07 * fps))), max(3, int(round(0.1 * fps)))


def min_flight_frames(cfg, fps):
    """Nombre minimal d'images observées pour ajuster un vol, à la cadence d'analyse ``fps`` (P2-321).

    ``cfg.min_flight_frames`` est réglé pour 30 i/s (4 images ≈ 0,13 s). Exprimé en durée (arrondi au-dessus, jamais
    moins de 3 images) : inchangé à 25 et 30 i/s ; à 60 i/s (``analysis_fps`` = 0) 4 images ne faisaient que 0,07 s
    (une saccade de détection devenait un « vol ») -> 8 ; à 10-20 i/s une passe courte (< 0,4 s de vol libre, passe
    à la rebondie reçue juste après le rebond) n'était jamais ajustée -> 3."""
    fps = float(fps or 30.0)
    return max(3, int(np.ceil(cfg.min_flight_frames * fps / 30.0 - 1e-9)))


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
    min_frames = min_flight_frames(cfg, fps)
    max_len = max(min_frames, int(round(getattr(cfg, "max_flight_s", 3.5) * fps)))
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
        if len(obs) < min_frames:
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
        bounce = _try_bounce(cam, cfg, fr, uv, fps, p0, v0, rms, start_hint, end_hint, e + 1 if b != -1 else None)
        if bounce is not None:
            p0, v0, rms, bextra = bounce
        fl = Flight(int(fr[0]), int(e), p0, v0, rms, a if a != -1 else None, b if b != -1 else None)
        if bounce is not None:
            fl.extra.update(bextra)
        if landed is not None:
            fl.extra["pose_sur_l_eau"] = True
        pos = fl.positions(fps)
        L, W = cfg.pool.length, cfg.pool.width
        inside = (pos[:, 0] > -2.5) & (pos[:, 0] < L + 2.5) & (pos[:, 1] > -1.5) & (pos[:, 1] < W + 1.5) & \
            (pos[:, 2] < 8.0)
        # R52 : vitesse impossible en water-polo (> 100 km/h ; record des tirs ≈ 90 km/h) ou vol sous l'eau :
        # vu sur Q2 (vols à 158 et 177 km/h, hauteur négative) = ballon confondu entre deux images
        impossible = fl.speed_kmh > 100.0 or float(np.max(pos[:, 2])) < -0.2
        if getattr(cfg, "profil", "site") == "local" and (rms > 12.0 or not inside.all() or impossible):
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
        if pickup is not None:
            # P2-315 : ballon retombé sur l'eau puis ramassé par une joueuse PRÈS du point d'arrivée (passe « mouillée »
            # ou ballon perdu) : la joueuse qui le ramasse est notée, sans en faire une receveuse du vol.
            xy = np.asarray(players[pickup[0]]["traj"][min(pickup[1], n - 1)], float)[:2]
            if np.all(np.isfinite(xy)) and float(np.hypot(*(xy - pos[-1, :2]))) <= PICKUP_RADIUS_M:
                fl.extra["ramasse_par"], fl.extra["ramasse_frame"] = int(pickup[0]), int(pickup[1])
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


def ball_ground_xy(cam, cfg, ball2d):
    """Position (x, y) du ballon sur le bassin, à hauteur de main, image par image (NaN si non vu)."""
    out = np.full((len(ball2d), 2), np.nan)
    ok = np.isfinite(ball2d[:, 0])
    if ok.any():
        out[ok] = cam.backproject_to_height(ball2d[ok, :2], cfg.hand_height_m)[:, :2]
    return out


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


def _team_context(players, ball_xy, f0, f1, max_d=2.0):
    """R53 : équipe qui a le ballon sur la fenêtre [f0, f1] (2 à 3 s avant ou après une action) : à chaque
    image où le ballon est localisé, la joueuse la plus proche (≤ max_d m) vote pour son équipe.
    Renvoie (équipe, part des votes, nombre de votes)."""
    if ball_xy is None:
        return None, 0.0, 0
    votes = {}
    for f in range(max(0, f0), min(len(ball_xy), f1 + 1)):
        xy = ball_xy[f]
        if not np.isfinite(xy[0]):
            continue
        best = None
        for p in players.values():
            tr = p.get("traj")
            if tr is None or f >= len(tr) or not np.isfinite(tr[f, 0]) or p.get("team") not in ("A", "B"):
                continue
            d = float(np.hypot(tr[f, 0] - xy[0], tr[f, 1] - xy[1]))
            if d <= max_d and (best is None or d < best[0]):
                best = (d, p["team"])
        if best:
            votes[best[1]] = votes.get(best[1], 0) + 1
    if not votes:
        return None, 0.0, 0
    t = max(votes, key=votes.get)
    return t, votes[t] / sum(votes.values()), sum(votes.values())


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


def _gk_near(players, team, xy, f, max_d, depth_tol=2.5):
    """Gardienne de l'équipe `team` à moins de max_d m de xy à l'image f ? (tolérance × depth_tol en y)"""
    for p in players.values():
        if p.get("cls") != "GK" or p.get("team") != team or p.get("traj") is None:
            continue
        tr = p["traj"]
        for ff in (f, f - 1, f + 1, f - 3, f + 3):
            if 0 <= ff < len(tr) and np.isfinite(tr[ff, 0]):
                # profondeur (y) mal mesurée depuis le bord : tolérance double en y
                if abs(tr[ff, 0] - xy[0]) <= max_d and abs(tr[ff, 1] - xy[1]) <= depth_tol * max_d:
                    return True
                break
    return False


SHOT_MAX_D0_M = 10.0      # un tir part à moins de 10 m de la cage
SHOT_MIN_KMH = 25.0
SHOT_AIM_MARGIN_M = 3.0   # visée (cadré / hors cadre) ; la sélection d'un tir tolère 3 fois plus (profondeur imprécise)
CONTEXT_S = 2.5          # fenêtre de contexte avant / après une action
REBOUND_S = 1.0           # rebond (contre / parade) : le ballon repart en sens inverse dans la seconde


def _aim(pos, gx):
    """(vers la cage ?, distance départ, distance arrivée, ordonnée où la trajectoire coupe la ligne de but)."""
    d0, d1 = abs(pos[0, 0] - gx), abs(pos[-1, 0] - gx)
    dx, dy = pos[-1, 0] - pos[0, 0], pos[-1, 1] - pos[0, 1]
    toward = d1 < d0 - 0.5 and abs(dx) > 1e-6
    y_goal = pos[0, 1] + dy * (gx - pos[0, 0]) / dx if abs(dx) > 1e-6 else np.inf
    return toward, d0, d1, y_goal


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
                    cross = fl.goal_crossing(gx)     # P2-319 : traînée comprise ; P2-320 : après le rebond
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
        end_xy = pos[-1, :2]
        if fl.to_player is not None and kind != "tir":
            cp = fl.catch_point(fps)          # P2-322 : jusqu'à la réception, pas l'image d'avant
            if np.all(np.isfinite(cp)):
                end_xy = cp[:2]
        horiz = float(np.hypot(*(end_xy - pos[0, :2])))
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
            # P2-320 : rebond sur l'eau ajusté (tir « à la rebondie », passe rebondie) — candidat à vérifier
            "rebond": bool(fl.extra.get("rebond")),
        })
    return events


def classify_flights_context(flights, players, cfg, fps, ball_xy=None):
    """Passe / interception / tir (+ issue).

    R53 (d'après les avis de l'utilisatrice sur Q2) : un TIR se reconnaît à la trajectoire du ballon, pas à
    la joueuse la plus proche (souvent la défenseuse collée à la tireuse) :
      - le ballon part à moins de 10 m d'une cage, vite (≥ 25 km/h), VERS elle, et sa droite coupe la ligne
        de but à moins de 3 m des poteaux ;
      - puis soit il repart en sens inverse dans la seconde (rebond : parade de la gardienne si elle est là
        ou si le ballon a fini près de la ligne, sinon tir contré), soit il finit à moins de 2,5 m de la ligne
        (but s'il l'a franchie entre les poteaux, arrêt s'il finit chez la gardienne, sinon hors cadre / cadré).
    L'équipe du tir est celle qui attaque cette cage ; le rebond n'est pas compté comme une action à part."""
    L, W, gw = cfg.pool.length, cfg.pool.width, cfg.pool.goal_width
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    attacker = {(L if left_def[t] else 0.0): t for t in ("A", "B")}      # cage -> équipe qui l'attaque
    flights = sorted(flights, key=lambda f: f.f_start)
    P = [fl.positions(fps) for fl in flights]
    consumed = set()
    events = []
    for k, fl in enumerate(flights):
        if k in consumed:
            continue
        pos = P[k]
        # R53 : « passe » à soi-même ou de moins de 2 m = la joueuse garde le ballon, pas une action
        # (sauf ballon frappé fort : un tir contré peut n'avancer que d'un mètre)
        if fl.speed_kmh < SHOT_MIN_KMH and (float(np.hypot(*(pos[-1, :2] - pos[0, :2]))) < 2.0 or (
                fl.from_player is not None and fl.from_player == fl.to_player)):
            continue
        ta = players[fl.from_player]["team"] if fl.from_player is not None else None
        tb = players[fl.to_player]["team"] if fl.to_player is not None else None
        team_src = "joueuse" if ta is not None else None
        if ta is None:
            ta_, c = _team_near(players, pos[0, :2], fl.f_start)
            if ta_ is not None and c >= 0.6:
                ta, team_src = ta_, "voisinage"
        if tb is None:
            tb_, c = _team_near(players, pos[-1, :2], fl.f_end)
            tb = tb_ if c >= 0.6 else None
        # R53 : au contact, une adversaire est souvent presque aussi près que la porteuse. On regarde donc qui
        # avait le ballon pendant les 2,5 s AVANT et qui l'a pendant les 2,5 s APRÈS (demande de l'utilisatrice).
        # Une extrémité est « sûre » si une équipe domine nettement ; sinon on garde l'hypothèse la plus
        # fréquente en jeu : une passe (≈ 4 passes pour 1 perte).
        w = int(round(CONTEXT_S * fps))
        ca = _team_context(players, ball_xy, fl.f_start - w, fl.f_start)
        cb = _team_context(players, ball_xy, fl.f_end, fl.f_end + w)
        if ca[0] is not None and ca[1] >= 0.7 and ca[2] >= 3:
            if ta != ca[0]:
                ta, team_src = ca[0], "avant l'action"
        if cb[0] is not None and cb[1] >= 0.7 and cb[2] >= 3:
            tb = cb[0]
        sure_a = ca[0] == ta and ca[1] >= 0.7 and ca[2] >= 3
        sure_b = cb[0] == tb and cb[1] >= 0.7 and cb[2] >= 3
        if ta is not None and tb is not None and ta != tb and not (sure_a and sure_b):
            if sure_a or not sure_b:
                tb = ta
            else:
                ta, team_src = tb, "après l'action"
        kind, issue, blocker, on_target, is_shot, gx = "vol", None, None, False, False, None
        from_gk = fl.from_player is not None and players[fl.from_player]["cls"] == "GK"
        if not from_gk and fl.speed_kmh >= SHOT_MIN_KMH:
            for g in (0.0, L):
                toward, d0, d1, yg = _aim(pos, g)
                # R53 : la profondeur (y) est mal mesurée par une caméra de bord ; on exige donc surtout que le
                # ballon avance VERS la cage (x) : au moins 1,5 m, et 40 % de son déplacement
                dxa = abs(pos[-1, 0] - pos[0, 0])
                dl = float(np.hypot(*(pos[-1, :2] - pos[0, :2]))) or 1.0
                if not (toward and d0 <= SHOT_MAX_D0_M and dxa >= 1.5 and dxa / dl >= 0.4
                        and abs(yg - W / 2) <= gw / 2 + 3 * SHOT_AIM_MARGIN_M):
                    continue
                att = attacker[g]
                defd = "B" if att == "A" else "A"
                # rebond : mouvement suivant qui repart en sens inverse dans la seconde
                reb = None
                for j in range(k + 1, len(flights)):
                    gap = (flights[j].f_start - fl.f_end) / fps
                    if gap > REBOUND_S:
                        break
                    if gap < -0.2:
                        continue
                    va, vb = pos[-1, :2] - pos[0, :2], P[j][-1, :2] - P[j][0, :2]
                    nv = np.linalg.norm(va) * np.linalg.norm(vb)
                    if nv > 0 and float(va @ vb) / nv < -0.3:
                        reb = j
                        break
                in_mouth = abs(pos[-1, 1] - W / 2) < gw / 2
                past = (pos[-1, 0] - g) * (1 if g > L / 2 else -1) > 0.1
                at_gk = _gk_near(players, defd, pos[-1, :2], fl.f_end, 2.5) or (
                    fl.to_player is not None and players[fl.to_player]["cls"] == "GK" and players[fl.to_player]["team"] == defd)
                on_target = abs(yg - W / 2) < gw / 2
                if past and in_mouth:
                    issue = "but"
                elif reb is not None:
                    if at_gk or d1 <= 2.0:
                        issue, on_target = "arrêt", True
                    else:
                        issue = "contré"
                        blocker = _closest_opponent(players, att, pos[-1, :2], fl.f_end, max_d=2.0)
                    consumed.add(reb)
                elif d1 < 2.5 or (at_gk and d1 < 4.0):
                    # sans rebond : la gardienne doit vraiment avoir le ballon (pas de tolérance en profondeur)
                    if at_gk and (_gk_near(players, defd, pos[-1, :2], fl.f_end, 2.5, depth_tol=1.0) or (
                            fl.to_player is not None and players[fl.to_player]["cls"] == "GK")):
                        issue, on_target = "arrêt", True
                    elif not on_target:
                        issue = "hors cadre"
                    else:
                        issue = "cadré (issue à vérifier)"
                else:
                    continue
                is_shot, gx = True, g
                if ta != att:
                    team_src = "direction du tir"
                    ta = att
                    if fl.from_player is not None and players[fl.from_player]["team"] != att:
                        fl.from_player = None          # la plus proche était la défenseuse
                break
        if is_shot:
            kind = "tir"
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
            "distance_tir_m": round(float(abs(pos[0, 0] - gx)), 1) if kind == "tir" else None,
            "x_depart_m": round(float(pos[0, 0]), 2), "y_depart_m": round(float(pos[0, 1]), 2),
            "x_arrivee_m": round(float(pos[-1, 0]), 2), "y_arrivee_m": round(float(pos[-1, 1]), 2),
            "cage_x_m": (round(float(gx), 2) if kind == "tir" else None),
            "statut": "candidat à vérifier",
            "erreur_reproj_px": round(fl.rms_px, 1), "source": fl.extra.get("source", "vol ajusté"),
        })
    return events


RESTART_HALF_M = 2.0       # remise en jeu après un but : ballon immobile près de la ligne médiane
RESTART_STILL_S = 1.5
RESTART_WINDOW_S = (4.0, 45.0)
COUNTER_MIN_M = 10.0       # contre-attaque : le ballon remonte d'au moins 10 m vers la cage adverse…
COUNTER_MIN_S = 2.0        # R58 (avis) : moins de 2 s = une longue passe, pas une contre-attaque
COUNTER_MAX_S = 5.0        # … en moins de 5 s (une attaque ordinaire met 7 à 10 s pour s installer)
COUNTER_ZONE_M = 7.0       # … jusqu'en zone d'attaque (à moins de 7 m de la cage adverse)


def derive_events(events, ball_xy, cfg, fps):
    """R53 : statistiques poussées du rapport complet, déduites des actions et du trajet du ballon.

    - BUT : un tir suivi (4 à 45 s plus tard, sans autre tir entre-temps) d'un ballon immobile ≥ 1,5 s à
      moins de 2 m de la ligne médiane = remise en jeu au centre, qui n'a lieu qu'après un but. L'issue du
      tir devient « but » (equipe = équipe du tir) ; le tir garde sa trace (« but_par » = « remise au centre »).
    - CONTRE-ATTAQUE : le ballon part de la zone défensive d'une équipe (à moins de 8 m de sa cage) et arrive
      en moins de 5 s dans sa zone d'attaque (à moins de 7 m de la cage adverse), soit au moins 10 m de remontée.
    Ajoute les contre-attaques à la liste (type « contre-attaque ») et la renvoie triée par instant."""
    L = cfg.pool.length
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    if ball_xy is None or not len(ball_xy):
        return events
    n = len(ball_xy)
    x = ball_xy[:, 0]
    # ballon immobile au centre, par fenêtres
    still_w = max(2, int(RESTART_STILL_S * fps))
    near_c = np.isfinite(x) & (np.abs(x - L / 2) < RESTART_HALF_M)
    shots = sorted((e for e in events if e["type"] == "tir"), key=lambda e: e["frame_debut"])
    for i, e in enumerate(shots):
        if e.get("issue") == "but":
            continue
        a = int(e["frame_fin"] + RESTART_WINDOW_S[0] * fps)
        b = int(e["frame_fin"] + RESTART_WINDOW_S[1] * fps)
        if i + 1 < len(shots):
            b = min(b, int(shots[i + 1]["frame_debut"]))
        b = min(b, n - still_w)
        for f in range(max(0, a), b):
            seg = slice(f, f + still_w)
            if near_c[seg].sum() >= 0.7 * still_w:
                xy = ball_xy[seg]
                xy = xy[np.isfinite(xy[:, 0])]
                if len(xy) >= 3 and float(np.ptp(xy[:, 0])) < 1.0 and float(np.ptp(xy[:, 1])) < 1.5:
                    e["issue"], e["cadre"], e["but_par"] = "but", True, "remise au centre"
                    break
    # contre-attaques : lues sur le seul trajet du ballon (l'équipe d'une perte est souvent douteuse)
    out = list(events)
    attacker = {(L if left_def[t] else 0.0): t for t in ("A", "B")}
    w = int(COUNTER_MAX_S * fps)
    f = 0
    while f < n - 1:
        if not np.isfinite(x[f]):
            f += 1
            continue
        hit = None
        for g, team in attacker.items():
            own = L - g                                     # cage défendue par `team`
            if abs(x[f] - own) > 8.0:                       # départ dans sa zone défensive
                continue
            seg = x[f + 1:min(n, f + w)]
            ok = np.isfinite(seg) & (np.abs(g - seg) <= abs(g - x[f]) - COUNTER_MIN_M) & (np.abs(g - seg) <= COUNTER_ZONE_M)
            if ok.any():
                f1_ = f + 1 + int(np.argmax(ok))
                # R58 (avis) : en moins de 2 s, c'est une seule longue passe, pas une contre-attaque
                hit = (team, f1_, "passe" if (f1_ - f) / fps < COUNTER_MIN_S else "contre-attaque")
                break
        if hit is None:
            f += 1
            continue
        team, f1, kind_ = hit
        if kind_ == "passe":
            if not any(e.get("type") == "passe" and abs(e["frame_debut"] - f) <= fps for e in out):
                out.append({"type": "passe", "frame_debut": f, "frame_fin": f1, "t_debut_s": round(f / fps, 2),
                            "duree_s": round((f1 - f) / fps, 2), "de": None, "vers": None, "equipe": team,
                            "distance_m": round(abs(x[f1] - x[f]), 1), "hauteur_max_m": None, "vitesse_kmh": None,
                            "cadre": None, "issue": "longue passe", "contre_par": None,
                            "equipe_par": "sens de la passe", "distance_tir_m": None, "statut": "candidat à vérifier",
                            "erreur_reproj_px": None, "source": "trajet du ballon"})
            f = f1 + 1
            continue
        out.append({"type": "contre-attaque", "frame_debut": f, "frame_fin": f1,
                    "t_debut_s": round(f / fps, 2), "duree_s": round((f1 - f) / fps, 2),
                    "de": None, "vers": None, "equipe": team,
                    "distance_m": round(abs(x[f1] - x[f]), 1), "hauteur_max_m": None, "vitesse_kmh": None,
                    "cadre": None, "issue": None, "contre_par": None, "equipe_par": "sens de la remontée",
                    "distance_tir_m": None, "statut": "candidat à vérifier", "erreur_reproj_px": None,
                    "source": "trajet du ballon"})
        f = f1 + int(10 * fps)                              # une contre-attaque à la fois
    out.sort(key=lambda e: e["frame_debut"])
    return out


POSS_MIN_S = 1.5          # R62 : une possession dure au moins 1,5 s (au contact, la plus proche change sans cesse)
STOP_STILL_S = 2.0         # arrêt de jeu (coup franc) : ballon quasi immobile ≥ 2 s hors du centre
STOP_STILL_M = 0.8
CHAIN_S = 3.0              # deux actions à moins de 3 s s'enchaînent (même phase de jeu)


def _stoppages(ball_xy, cfg, fps):
    """Instants (f0, f1, x, y) où le ballon reste quasi immobile ≥ 1 s hors du rond central : coup franc,
    faute, sortie de balle… (ballon tenu au-dessus de l'eau, le jeu reprend par une passe)."""
    L = cfg.pool.length
    n = len(ball_xy)
    w = max(3, int(STOP_STILL_S * fps))
    out, f = [], 0
    while f < n - w:
        seg = ball_xy[f:f + w]
        ok = np.isfinite(seg[:, 0])
        if ok.sum() >= 0.7 * w:
            q = seg[ok]
            if np.ptp(q[:, 0]) < STOP_STILL_M and np.ptp(q[:, 1]) < 1.5 * STOP_STILL_M:
                g = f + w
                c = np.median(q, 0)
                while g < n and (not np.isfinite(ball_xy[g, 0]) or float(np.hypot(*(ball_xy[g] - c))) < STOP_STILL_M):
                    g += 1
                if abs(c[0] - L / 2) >= 2.0:
                    out.append((f, g, float(c[0]), float(c[1])))
                f = g
                continue
        f += 1
    return out


def _holder_timeline(players, ball_xy, fps, max_d=2.0, cfg=None):
    """Équipe porteuse image par image (0 = personne, 1 = A, 2 = B), lissée (majorité sur 1 s).

    R65 (contrôle à l'image, Q2 226 s) : en attaque placée, la défenseuse colle à la porteuse ; la joueuse la
    plus proche du ballon est alors souvent l'adversaire. Si les deux équipes ont une joueuse à moins de 1 m
    d'écart l'une de l'autre autour du ballon, le ballon est donné à l'équipe qui ATTAQUE la moitié où il se
    trouve (règle de jeu : on attaque dans la moitié adverse)."""
    n = len(ball_xy)
    dA = np.full(n, np.inf)
    dB = np.full(n, np.inf)
    for p in players.values():
        tr = p.get("traj")
        if tr is None or p.get("team") not in ("A", "B"):
            continue
        tr = np.asarray(tr, float)[:n]
        d = np.hypot(tr[:, 0] - ball_xy[:len(tr), 0], tr[:, 1] - ball_xy[:len(tr), 1])
        d = np.where(np.isfinite(d), d, np.inf)
        tgt = dA if p["team"] == "A" else dB
        tgt[:len(d)] = np.minimum(tgt[:len(d)], d)
    raw = np.zeros(n, np.int8)
    raw[(dA <= max_d) & (dA < dB)] = 1
    raw[(dB <= max_d) & (dB <= dA)] = 2
    if cfg is not None:
        L = cfg.pool.length
        a_attacks_left = not cfg.team_a.defends_left_goal          # A attaque la cage x = 0
        with np.errstate(invalid="ignore"):
            close = (dA <= max_d) & (dB <= max_d) & (np.abs(dA - dB) < 1.0)
        x = ball_xy[:, 0]
        in_left = np.isfinite(x) & (x < L / 2)
        att = np.where(in_left, 1 if a_attacks_left else 2, 2 if a_attacks_left else 1).astype(np.int8)
        raw[close & np.isfinite(x)] = att[close & np.isfinite(x)]
    w = max(3, int(fps))
    out = np.zeros(n, np.int8)
    for f in range(n):
        seg = raw[max(0, f - w // 2):f + w // 2 + 1]
        a, b = int((seg == 1).sum()), int((seg == 2).sum())
        if a + b >= max(2, w // 3):
            out[f] = 1 if a > b else (2 if b > a else 0)
    return out


def _possession_changes(events, players, ball_xy, cfg, fps):
    L = cfg.pool.length
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    if ball_xy is None or not len(ball_xy):
        return events
    hold = _holder_timeline(players, ball_xy, fps, cfg=cfg)
    n = len(hold)
    out = list(events)
    # segments de possession (on ignore les trous), puis on ne garde que les possessions d'au moins 1,5 s :
    # au contact, la joueuse la plus proche du ballon change sans cesse d'équipe
    segs = []
    f = 0
    while f < n:
        h = int(hold[f])
        if h == 0:
            f += 1
            continue
        g = f
        while g < n and int(hold[g]) in (0, h) and (int(hold[g]) == h or g - f < n):
            if int(hold[g]) == 0:
                k = g
                while k < n and int(hold[k]) == 0:
                    k += 1
                if k - g > 2 * fps or k >= n or int(hold[k]) != h:
                    break
                g = k
                continue
            g += 1
        segs.append([h, f, g])
        f = g
    keep = [sg for sg in segs if (sg[2] - sg[1]) >= POSS_MIN_S * fps]
    merged = []
    for sg in keep:
        if merged and merged[-1][0] == sg[0]:
            merged[-1][2] = sg[2]
        else:
            merged.append(list(sg))
    # R63 (règle des 28 s) : une équipe ne peut pas garder le ballon plus de 28 s de jeu sans tirer. Une
    # possession plus longue (en vidéo, arrêts compris) contient donc un tir non vu suivi d'un rebond récupéré
    # ou d'un corner (temps remis à 18 s). On le place au passage du ballon le plus près de la cage attaquée.
    from .rules import POSSESSION_S, VIDEO_PER_PLAY_S
    lim = POSSESSION_S * VIDEO_PER_PLAY_S * fps
    for h, a, b in merged:
        if b - a <= lim:
            continue
        team = "A" if h == 1 else "B"
        gx = L if left_def[team] else 0.0
        xs = ball_xy[a:b, 0]
        ok = np.flatnonzero(np.isfinite(xs))
        if not len(ok):
            continue
        k = int(ok[np.argmin(np.abs(xs[ok] - gx))])
        f = a + k
        if any(e.get("type") in ("tir", "coup franc", "exclusion") and abs(e["frame_debut"] - f) <= 4 * fps for e in out):
            continue
        out.append({"type": "tir", "frame_debut": int(f), "frame_fin": int(f + fps), "t_debut_s": round(f / fps, 2),
                    "duree_s": 1.0, "de": None, "vers": None, "equipe": team, "distance_m": None, "hauteur_max_m": None,
                    "vitesse_kmh": None, "cadre": None, "issue": "rebond récupéré (temps remis à 18 s)",
                    "contre_par": None, "equipe_par": "possession de plus de 28 s",
                    "distance_tir_m": round(float(abs(xs[k] - gx)), 1), "statut": "candidat à vérifier",
                    "erreur_reproj_px": None, "source": "règle des 28 s", "cage_x_m": gx,
                    "x_depart_m": round(float(ball_xy[f, 0]), 2), "y_depart_m": round(float(ball_xy[f, 1]), 2)})
    for prev, cur in zip(merged[:-1], merged[1:]):
        if cur[1] - prev[2] > 3 * fps:
            continue                               # trop de temps sans porteuse : cause inconnue
        last_f, f = prev[2] - 1, cur[1]
        tb = "A" if prev[0] == 1 else "B"
        explained = any(e.get("type") in ("coup franc", "tir", "perte/interception", "exclusion", "sprint")
                        and e["frame_debut"] - 3 * fps <= f and last_f <= e.get("frame_fin", e["frame_debut"]) + 2 * fps
                        for e in out)
        if explained:
            continue
        xy = ball_xy[last_f]
        if not np.isfinite(xy[0]):
            ok = np.flatnonzero(np.isfinite(ball_xy[prev[1]:prev[2], 0]))
            if not len(ok):
                continue
            last_f = prev[1] + int(ok[-1])
            xy = ball_xy[last_f]
        gx = L if left_def[tb] else 0.0                  # cage attaquée par l'équipe qui perd le ballon
        near = abs(xy[0] - gx) <= 6.0
        base = {"frame_debut": int(last_f), "frame_fin": int(f), "t_debut_s": round(last_f / fps, 2),
                "duree_s": round((f - last_f) / fps, 2), "de": None, "vers": None, "equipe": tb,
                "distance_m": None, "hauteur_max_m": None, "vitesse_kmh": None, "contre_par": None,
                "distance_tir_m": round(float(abs(xy[0] - gx)), 1), "statut": "candidat à vérifier",
                "erreur_reproj_px": None, "x_depart_m": round(float(xy[0]), 2), "y_depart_m": round(float(xy[1]), 2)}
        if near:
            out.append({**base, "type": "tir", "issue": "contré", "cadre": False, "cage_x_m": gx,
                        "equipe_par": "porteuse avant le changement", "source": "changement de possession devant la cage"})
        else:
            out.append({**base, "type": "perte/interception", "issue": "interception", "cadre": None,
                        "equipe_par": "porteuse avant le changement", "source": "changement de possession"})
    out.sort(key=lambda e: e["frame_debut"])
    return out


def link_sequences(events, players, ball_xy, cfg, fps):
    """R54 : enchaînements (demande de l'utilisatrice : coup franc → passe → tir, passes pendant une
    contre-attaque, contre-faute, règle des 2 m).

    - Chaque arrêt de jeu (ballon immobile ≥ 1 s) devient un « coup franc » ; l'équipe qui le joue est celle
      qui a le ballon juste après. Si c'est l'AUTRE équipe que celle qui l'avait avant : faute offensive
      (« contre-faute ») ou, si le ballon était à moins de 2 m de la cage attaquée, hors-jeu des 2 m — compté
      comme perte de balle pour l'équipe qui l'avait.
    - Les actions à moins de 3 s l'une de l'autre sont une même « phase » (numéro de séquence) ; la première
      action qui suit un coup franc est notée « après coup franc ».
    - Une contre-attaque englobe les passes et le tir qui la suivent ; son équipe est celle de ces actions
      (si elles sont sûres), sinon celle qui porte le ballon pendant la remontée, sinon le sens de la remontée.
      Le tir qui la conclut est noté « sur contre-attaque »."""
    if ball_xy is None or not len(ball_xy):
        return events
    L = cfg.pool.length
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    w = int(2.5 * fps)
    out = list(events)
    # R55 : sprint de début de période — équipe de la première joueuse qui contrôle le ballon
    from .reference import period_start
    f_take, _f_whistle = period_start(ball_xy, cfg, fps)
    if f_take is not None:
        won = _team_context(players, ball_xy, f_take, f_take + int(4 * fps), max_d=3.0)
        if won[0] is None or won[1] < 0.6:
            t_, c_ = _team_near(players, ball_xy[f_take], f_take, max_d=4.0)
            won = (t_, c_, 1)
        out.append({"type": "sprint", "frame_debut": _f_whistle, "frame_fin": f_take,
                    "t_debut_s": round(_f_whistle / fps, 2), "duree_s": round((f_take - _f_whistle) / fps, 2),
                    "de": None, "vers": None, "equipe": won[0] if won[1] >= 0.6 else None,
                    "distance_m": None, "hauteur_max_m": None, "vitesse_kmh": None, "cadre": None,
                    "issue": "remporté", "contre_par": None, "equipe_par": "première porteuse du ballon",
                    "distance_tir_m": None, "statut": "candidat à vérifier", "erreur_reproj_px": None,
                    "source": "début de période"})
    for f0, f1, x, y in _stoppages(ball_xy, cfg, fps):
        before = _team_context(players, ball_xy, f0 - w, f0, max_d=2.0)
        after = _team_context(players, ball_xy, f1, f1 + w, max_d=2.0)
        tb = before[0] if before[1] >= 0.7 and before[2] >= 3 else None
        ta = after[0] if after[1] >= 0.7 and after[2] >= 3 else None
        e = {"type": "coup franc", "frame_debut": f0, "frame_fin": f1, "t_debut_s": round(f0 / fps, 2),
             "duree_s": round((f1 - f0) / fps, 2), "de": None, "vers": None, "equipe": ta,
             "distance_m": None, "hauteur_max_m": None, "vitesse_kmh": None, "cadre": None, "issue": None,
             "contre_par": None, "equipe_par": "reprise du jeu" if ta else None, "distance_tir_m": None,
             "statut": "candidat à vérifier", "erreur_reproj_px": None, "source": "arrêt du ballon",
             "x_depart_m": round(x, 2), "y_depart_m": round(y, 2)}
        gx = L if (tb and left_def[tb]) else 0.0            # cage attaquée par l'équipe qui avait le ballon
        W_ = cfg.pool.width
        if tb and ta and tb != ta and abs(x - gx) <= 3.0:
            # R61 (avis : « hors-jeu 2 m » à 294,6 s était un tir arrêté) : ballon immobile tout près de la cage
            # attaquée puis repris par la défense = la gardienne a le ballon (tir arrêté) ; dans un coin, près
            # de la ligne de but = ballon sorti (tir hors cadre, renvoi). Le vrai hors-jeu des 2 m est rare.
            central = abs(y - W_ / 2) <= 4.0
            out.append({**e, "type": "tir", "equipe": tb, "equipe_par": "avant l'arrêt", "cadre": central,
                        "issue": "arrêt" if central else "hors cadre", "vers": None,
                        "source": "ballon tenu par la gardienne" if central else "ballon sorti près de la cage",
                        "cage_x_m": gx, "x_arrivee_m": round(x, 2), "y_arrivee_m": round(y, 2)})
            e["issue"] = "renvoi de la gardienne" if central else "renvoi (ballon sorti)"
        elif tb and ta and tb == ta and abs(x - gx) <= 2.5 and abs(y - W_ / 2) > 4.0:
            # R62 : corner = ballon sorti par la gardienne (ou une défenseuse) ; l'attaque le garde
            out.append({**e, "type": "tir", "equipe": tb, "equipe_par": "avant l'arrêt", "cadre": True,
                        "issue": "arrêt", "vers": None, "source": "corner (ballon dévié derrière la ligne)",
                        "cage_x_m": gx, "x_arrivee_m": round(x, 2), "y_arrivee_m": round(y, 2)})
            e["issue"] = "corner"
        elif tb and ta and tb != ta and abs(x - gx) <= 8.0:   # faute offensive : en zone d'attaque
            e["issue"] = "contre-faute ou balle coulée"
            e["perte_pour"] = tb
            out.append({**e, "type": "perte/interception", "equipe": tb, "equipe_par": "avant l'arrêt",
                        "issue": "contre-faute", "source": "faute offensive"})
        out.append(e)
    out.sort(key=lambda e: e["frame_debut"])
    # R62 : chaque changement de possession a une cause. Porteuse = joueuse la plus proche du ballon (≤ 2 m),
    # lissée sur 1 s ; à chaque passage d'une équipe à l'autre sans arrêt de jeu ni tir déjà vu autour :
    # ballon à moins de 6 m de la cage attaquée = tir contré probable (la défense repart), sinon perte de balle.
    out = _possession_changes(out, players, ball_xy, cfg, fps)
    # R55 : changements de possession (équipe différente d'une action à la suivante)
    prev = None
    for e in out:
        if e["type"] in ("passe", "tir", "perte/interception", "coup franc", "sprint", "contre-attaque") and e.get("equipe") in ("A", "B"):
            holder = e["equipe"]                                       # équipe qui a le ballon au début de l'action
            if prev is not None and prev != holder:
                e["changement_possession"] = True
            prev = ("B" if holder == "A" else "A") if e["type"] == "perte/interception" else holder
    # phases
    seq, last_end, last_cf = 0, -10**9, -10**9
    for e in out:
        if e["frame_debut"] - last_end > CHAIN_S * fps or e["type"] == "coup franc":
            seq += 1
        e["sequence"] = seq
        if e["type"] == "coup franc":
            last_cf = e["frame_fin"]
        elif e["type"] in ("passe", "tir") and 0 <= e["frame_debut"] - last_cf <= CHAIN_S * fps:
            e["enchainement"] = "après coup franc"
            last_cf = -10**9
        last_end = max(last_end, e["frame_fin"])
    # contre-attaques : actions incluses, équipe, tir de conclusion
    for ca in (e for e in out if e["type"] == "contre-attaque"):
        a, b = ca["frame_debut"], ca["frame_fin"] + int(CHAIN_S * fps)
        inside = [e for e in out if e is not ca and a <= e["frame_debut"] <= b and e["type"] in ("passe", "tir")]
        votes = {}
        for e in inside:
            if e.get("equipe") in ("A", "B") and e.get("equipe_par") in ("joueuse", "avant l'action", "direction du tir"):
                votes[e["equipe"]] = votes.get(e["equipe"], 0) + 1
        carrier = _team_context(players, ball_xy, a, ca["frame_fin"], max_d=2.0)
        if votes:
            ca["equipe"], ca["equipe_par"] = max(votes, key=votes.get), "actions de la contre-attaque"
        elif carrier[0] and carrier[1] >= 0.7 and carrier[2] >= 5:
            ca["equipe"], ca["equipe_par"] = carrier[0], "porteuse du ballon"
        ca["frame_fin"] = max([ca["frame_fin"]] + [e["frame_fin"] for e in inside])
        ca["duree_s"] = round((ca["frame_fin"] - a) / fps, 2)
        ca["nb_passes"] = sum(e["type"] == "passe" for e in inside)
        for e in inside:
            e["enchainement"] = "pendant contre-attaque"
            if e["type"] == "tir":
                e["enchainement"] = "sur contre-attaque"
                ca["issue"] = "terminée par un tir" + (f" ({e['issue']})" if e.get("issue") else "")
    return out

