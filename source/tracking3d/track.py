"""Tracking multi-joueuses dans le repère piscine (mètres).

- Filtre de Kalman vitesse constante par piste (x, y, vx, vy).
- Association hongroise par classe de bonnet (équipe A / équipe B / gardiennes),
  avec porte de Mahalanobis.
- Cycle de vie : provisoire -> confirmée -> perdue -> morte.
- Recollage (stitching) a posteriori des fragments d'une même joueuse : fin d'un
  fragment et début d'un autre compatibles en temps, distance et vitesse de nage.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.signal import savgol_filter


class Kalman2D:
    def __init__(self, xy, dt, q=2.0, r=0.25):
        self.x = np.array([xy[0], xy[1], 0.0, 0.0])
        self.P = np.diag([r ** 2, r ** 2, 1.0, 1.0])
        self.F = np.eye(4)
        self.F[0, 2] = self.F[1, 3] = dt
        G = np.array([[dt ** 2 / 2, 0], [0, dt ** 2 / 2], [dt, 0], [0, dt]])
        self.Q = G @ G.T * q ** 2
        self.H = np.eye(2, 4)
        self.r = r

    def predict(self):
        self.x = self.F @ self.x
        self.P = self.F @ self.P @ self.F.T + self.Q
        return self.x[:2]

    def S(self, r=None):
        r = self.r if r is None else r
        return self.H @ self.P @ self.H.T + np.eye(2) * r ** 2

    def update(self, z, r=None):
        S = self.S(r)
        Kg = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + Kg @ (np.asarray(z) - self.H @ self.x)
        self.P = (np.eye(4) - Kg @ self.H) @ self.P


@dataclass
class Track:
    id: int
    cls: str
    kf: Kalman2D
    start: int
    hits: int = 1
    misses: int = 0
    confirmed: bool = False
    dead: bool = False
    frames: list = field(default_factory=list)   # (frame, x, y, u, v, r_px, measured)
    numbers: list = field(default_factory=list)  # votes OCR (numéro, confiance)


class MultiTracker:
    def __init__(self, cfg, fps):
        self.cfg, self.fps, self.dt = cfg, fps, 1.0 / fps
        self.tracks: list[Track] = []
        self.next_id = 1
        self.max_misses = int(cfg.max_lost_s * fps)

    def _meas_sigma(self, d):
        # incertitude croissante avec la distance caméra (fond de piscine)
        return 0.15 + 0.012 * d.r_dist if hasattr(d, "r_dist") else 0.25

    def step(self, frame_idx, dets, cam_center=None, caps_measured=True):
        if not caps_measured:
            # R52 : image « ballon seul » : les bonnets n'y sont pas cherchés -> prédiction seulement (ni raté,
            # ni nouvelle piste) ; la position prédite comble la trajectoire
            for t in self.tracks:
                if t.dead:
                    continue
                t.kf.predict()
                if t.confirmed:
                    t.frames.append((frame_idx, *t.kf.x[:2], np.nan, np.nan, np.nan, False))
            return
        for cls in ("A", "B", "GK"):
            cd = [d for d in dets if d.cls == cls]
            ct = [t for t in self.tracks if t.cls == cls and not t.dead]
            for t in ct:
                t.kf.predict()
            gate = self.cfg.gate_m
            if ct and cd:
                C = np.full((len(ct), len(cd)), 1e6)
                for i, t in enumerate(ct):
                    S_inv = np.linalg.inv(t.kf.S())
                    p = t.kf.x[:2]
                    for j, d in enumerate(cd):
                        e = d.X[:2] - p
                        eu = float(np.hypot(*e))
                        if eu > gate * (1 + 0.5 * min(t.misses, 10) / 10):
                            continue
                        m2 = float(e @ S_inv @ e)
                        C[i, j] = m2 + (0 if t.confirmed else 2.0)
                ri, cj = linear_sum_assignment(C)
                pairs = [(i, j) for i, j in zip(ri, cj) if C[i, j] < 1e5]
            else:
                pairs = []
            used_t = {i for i, _ in pairs}
            used_d = {j for _, j in pairs}
            for i, j in pairs:
                t, d = ct[i], cd[j]
                t.kf.update(d.X[:2])
                t.hits += 1
                t.misses = 0
                if t.hits >= self.cfg.confirm_hits:
                    t.confirmed = True
                t.frames.append((frame_idx, *t.kf.x[:2], d.u, d.v, d.r_px, True))
            for i, t in enumerate(ct):
                if i in used_t:
                    continue
                t.misses += 1
                if (not t.confirmed and t.misses > 2) or t.misses > self.max_misses:
                    t.dead = True
                elif t.confirmed:
                    t.frames.append((frame_idx, *t.kf.x[:2], np.nan, np.nan, np.nan, False))
            # nouvelles pistes (limitées : max 7 par équipe confirmées + provisoires)
            n_alive = sum(1 for t in ct if not t.dead and t.confirmed)
            cap = self.cfg.max_players_per_team + 2 if cls != "GK" else 3
            for j, d in enumerate(cd):
                if j in used_d or n_alive >= cap:
                    continue
                # éviter les doublons sur une piste existante très proche
                if any(np.hypot(*(d.X[:2] - t.kf.x[:2])) < 0.5 for t in ct if not t.dead):
                    continue
                t = Track(self.next_id, cls, Kalman2D(d.X[:2], self.dt), frame_idx)
                t.frames.append((frame_idx, d.X[0], d.X[1], d.u, d.v, d.r_px, True))
                self.next_id += 1
                self.tracks.append(t)
                n_alive += 1

    # ---------------------------------------------------------------- post
    def finished_tracks(self, min_len_s=1.0):
        out = []
        for t in self.tracks:
            if not t.confirmed:
                continue
            # retirer la queue prédite non mesurée
            while t.frames and not t.frames[-1][6]:
                t.frames.pop()
            if len(t.frames) >= min_len_s * self.fps:
                out.append(t)
        return out


def stitch_tracks(tracks, cfg, fps):
    """Relie les fragments : renvoie une liste de groupes [track, track, ...] = une joueuse."""
    tracks = sorted(tracks, key=lambda t: t.frames[0][0])
    groups = [[t] for t in tracks]
    changed = True
    while changed:
        changed = False
        best = None
        for i, gi in enumerate(groups):
            end = gi[-1].frames[-1]
            for j, gj in enumerate(groups):
                if i == j or gi[-1].cls != gj[0].cls:
                    continue
                st = gj[0].frames[0]
                gap = (st[0] - end[0]) / fps
                if gap <= 0 or gap > cfg.stitch_max_gap_s:
                    continue
                dist = np.hypot(st[1] - end[1], st[2] - end[2])
                # au-delà de 3 s de perte, vitesse moyenne de nage réaliste (1,8 m/s) et non la pointe
                vmax = cfg.max_speed_ms if gap <= 3.0 else min(cfg.max_speed_ms, 1.8)
                if dist > 0.8 + vmax * gap:
                    continue
                # pas de chevauchement avec d'autres membres du groupe j
                cost = dist + 0.5 * gap
                ni = _number_of(gi)
                nj = _number_of(gj)
                if ni is not None and nj is not None and ni != nj:
                    continue
                if ni is not None and ni == nj:
                    cost -= 2
                if best is None or cost < best[0]:
                    best = (cost, i, j)
        if best is not None:
            _, i, j = best
            groups[i] = groups[i] + groups[j]
            del groups[j]
            changed = True
    return groups


def _votes(group):
    votes = {}
    for t in group:
        for _, n, c in t.numbers:
            votes[n] = votes.get(n, 0) + c
    return votes


def _number_of(group, min_votes=2):
    votes = _votes(group)
    if not votes:
        return None
    n, v = max(votes.items(), key=lambda kv: kv[1])
    tot = sum(votes.values())
    if v >= min_votes and v / tot >= 0.5:
        return n
    return None


def split_on_number_change(tracks, trk, fps, min_side=3):
    """Coupe une piste quand les numéros lus changent durablement (échange d'identité lors
    d'un croisement entre deux joueuses de la même équipe)."""
    out = []
    for t in tracks:
        cur = t
        while True:
            v = cur.numbers
            cut = None
            for i in range(min_side, len(v) - min_side + 1):
                a = [x[1] for x in v[:i]][-6:]
                b = [x[1] for x in v[i:]][:6]
                na = max(set(a), key=a.count); nb = max(set(b), key=b.count)
                if na != nb and a.count(na) >= min_side and b.count(nb) >= min_side \
                        and a.count(na) / len(a) >= 0.7 and b.count(nb) / len(b) >= 0.7:
                    cut = (v[i - 1][0] + v[i][0]) // 2
                    break
            if cut is None:
                out.append(cur)
                break
            first = Track(cur.id, cur.cls, cur.kf, cur.start, confirmed=True)
            second = Track(trk.next_id, cur.cls, cur.kf, cut, confirmed=True)
            trk.next_id += 1
            first.frames = [f for f in cur.frames if f[0] < cut]
            second.frames = [f for f in cur.frames if f[0] >= cut]
            first.numbers = [x for x in cur.numbers if x[0] < cut]
            second.numbers = [x for x in cur.numbers if x[0] >= cut]
            if len(first.frames) >= fps * 0.5:
                out.append(first)
            if len(second.frames) < fps * 0.5:
                break
            cur = second
    return out


def assign_numbers(groups, min_votes=2.0, min_share=0.5):
    """Attribue les numéros sans doublon simultané : par ordre de confiance décroissante,
    un numéro n'est donné à un groupe que s'il n'est pas déjà porté au même moment par
    un autre groupe de la même équipe."""
    cands = []
    spans = []
    for gi, g in enumerate(groups):
        fr = np.array(sorted(f[0] for t in g for f in t.frames))
        spans.append(set(fr.tolist()))
        votes = _votes(g)
        tot = sum(votes.values()) or 1
        for n, w in votes.items():
            if w >= min_votes and w / tot >= min_share:
                cands.append((w, gi, n))
    cands.sort(reverse=True)
    out = [None] * len(groups)
    owners = {}
    for w, gi, n in cands:
        if out[gi] is not None:
            continue
        key = (groups[gi][0].cls, n)
        clash = any(len(spans[gi] & spans[o]) > 0.05 * min(len(spans[gi]), len(spans[o]))
                    for o in owners.get(key, []))
        if not clash:
            out[gi] = n
            owners.setdefault(key, []).append(gi)
    return out


def merge_by_number(groups):
    """Fusionne les groupes non chevauchants portant le même numéro dans la même classe."""
    by_key = {}
    rest = []
    for g in groups:
        n = _number_of(g)
        if n is None:
            rest.append(g)
            continue
        key = (g[0].cls, n)
        if key in by_key:
            fr_a = {f[0] for t in by_key[key] for f in t.frames}
            fr_b = {f[0] for t in g for f in t.frames}
            if len(fr_a & fr_b) < 0.05 * min(len(fr_a), len(fr_b)):
                by_key[key] = by_key[key] + g
                continue
            rest.append(g)
        else:
            by_key[key] = g
    return list(by_key.values()) + rest


def group_trajectory(group, fps, n_frames, smooth_s=0.6):
    """Trajectoire lissée d'une joueuse : tableau (n_frames, 2), NaN quand absente."""
    traj = np.full((n_frames, 2), np.nan)
    pix = np.full((n_frames, 3), np.nan)
    for t in group:
        for f, x, y, u, v, r, meas in t.frames:
            if 0 <= f < n_frames:
                traj[f] = (x, y)
                pix[f] = (u, v, r)
    # lissage par segments continus
    ok = np.isfinite(traj[:, 0])
    win = max(5, int(smooth_s * fps) | 1)
    idx = np.where(ok)[0]
    if len(idx):
        breaks = np.where(np.diff(idx) > 1)[0]
        for seg in np.split(idx, breaks + 1):
            if len(seg) > win:
                traj[seg] = savgol_filter(traj[seg], win, 2, axis=0)
    return traj, pix


def dedupe_groups(groups, max_dist=0.7, min_overlap=0.5):
    """Fusionne les groupes qui suivent la même joueuse en même temps (pistes doublons)."""
    def pos(g):
        d = {}
        for t in g:
            for f in t.frames:
                if f[6] or f[0] not in d:
                    d[f[0]] = (f[1], f[2])
        return d
    changed = True
    while changed:
        changed = False
        P = [pos(g) for g in groups]
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                if groups[i][0].cls != groups[j][0].cls:
                    continue
                common = P[i].keys() & P[j].keys()
                if len(common) < min_overlap * min(len(P[i]), len(P[j])):
                    continue
                d = np.median([np.hypot(P[i][f][0] - P[j][f][0], P[i][f][1] - P[j][f][1]) for f in common])
                if d < max_dist:
                    groups[i] = groups[i] + groups[j]
                    del groups[j]
                    changed = True
                    break
            if changed:
                break
    return groups
