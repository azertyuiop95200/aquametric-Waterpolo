"""Statistiques par joueuse : temps de présence, distance nagée, vitesses, zones, possession."""
from __future__ import annotations

import numpy as np


def presence_intervals(traj, fps, max_gap_s):
    """Intervalles [debut, fin] (frames) où la joueuse est sur le terrain.
    Les trous plus courts que max_gap_s (occlusions) sont comptés comme présence."""
    ok = np.isfinite(traj[:, 0])
    idx = np.where(ok)[0]
    if not len(idx):
        return []
    out = [[idx[0], idx[0]]]
    for f in idx[1:]:
        if f - out[-1][1] <= max_gap_s * fps:
            out[-1][1] = f
        else:
            out.append([f, f])
    return out


def fill_gaps(traj, intervals):
    """Interpole linéairement la trajectoire dans les occlusions courtes."""
    t = traj.copy()
    for s, e in intervals:
        seg = t[s:e + 1]
        ok = np.isfinite(seg[:, 0])
        if ok.sum() >= 2 and not ok.all():
            x = np.arange(len(seg))
            for k in range(2):
                seg[~ok, k] = np.interp(x[~ok], x[ok], seg[ok, k])
    return t


def zone_of(x, y, attack_right, cfg):
    """Zone tactique dans le repère d'attaque de l'équipe."""
    L, W = cfg.pool.length, cfg.pool.width
    xa = x if attack_right else L - x            # distance depuis le but défendu
    d_att = L - xa                                 # distance au but attaqué
    # vue de l'attaquante : en attaquant vers +X, sa gauche est du côté +Y
    yl = y if attack_right else W - y
    lat = "gauche" if yl > W * 2 / 3 else ("droite" if yl < W / 3 else "centre")
    if d_att <= 2:
        prof = "att_0-2m"
    elif d_att <= 5:
        prof = "att_2-5m"
    elif d_att <= 6:
        prof = "att_5-6m"
    elif xa <= 6:
        prof = "def_0-6m"
    elif xa < L / 2:
        prof = "def_milieu"
    else:
        prof = "att_milieu"
    return prof, lat


SMOOTH_S = 1.5
SWIM_MAX_MS = 2.5


def _smooth_segments(t, ok, w):
    """Moyenne glissante (fenêtre w images) séparément sur chaque séquence continue de positions valides."""
    out = t.copy()
    idx = np.flatnonzero(ok)
    if not len(idx):
        return out
    cuts = np.flatnonzero(np.diff(idx) > 1)
    for seg in np.split(idx, cuts + 1):
        if len(seg) < 3:
            continue
        k = min(w, len(seg) | 1 if len(seg) % 2 else len(seg) - 1)
        if k < 3:
            continue
        ker = np.ones(k) / k
        for c in (0, 1):
            x = t[seg, c]
            pad = np.r_[np.full(k // 2, x[0]), x, np.full(k // 2, x[-1])]
            out[seg, c] = np.convolve(pad, ker, mode="valid")
    return out


SPRINT_SPEED_MS = 2.0     # seuil de vitesse d'un sprint
SPRINT_MIN_S = 1.0        # durée minimale au-dessus du seuil
SPRINT_BRIDGE_S = 0.4     # creux plus courts (bruit de suivi, image non suivie) = même sprint


def count_sprints(v, fps, thr=SPRINT_SPEED_MS, min_s=SPRINT_MIN_S, bridge_s=SPRINT_BRIDGE_S):
    """Nombre de sprints : efforts au-dessus de ``thr`` m/s tenus au moins ``min_s`` s ; un creux sous le seuil (ou
    une image sans vitesse) de moins de ``bridge_s`` s ne coupe pas l'effort (P1-216 : avant, chaque passage au-dessus
    de 2 m/s comptait, même une seule image — une vitesse oscillant autour du seuil donnait des dizaines de sprints)."""
    above = np.asarray(np.nan_to_num(v, nan=0.0) > thr)
    runs, start = [], None
    for f, a in enumerate(above):
        if a and start is None:
            start = f
        elif not a and start is not None:
            runs.append([start, f - 1])
            start = None
    if start is not None:
        runs.append([start, len(above) - 1])
    merged = []
    for s, e in runs:
        if merged and s - merged[-1][1] - 1 < bridge_s * fps:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return sum(1 for s, e in merged if (e - s + 1) >= min_s * fps)


def player_stats(pid, info, cfg, fps, holder, attack_right_of_team, swapped=None):
    """``swapped`` (tableau booléen par image, facultatif) : côtés inversés après la mi-temps (P1-97)."""
    traj = info["traj"]
    iv = presence_intervals(traj, fps, cfg.stitch_max_gap_s)
    t = fill_gaps(traj, iv)
    present = np.zeros(len(t), bool)
    for s, e in iv:
        present[s:e + 1] = True
    ok = present & np.isfinite(t[:, 0])
    # R51 : distance sur la trajectoire LISSÉE (moyenne glissante d'1 s par séquence de présence). Sans lissage,
    # le bruit de position (± 0,2 à 0,3 m d'une image à l'autre) s'additionnait : une gardienne presque
    # immobile « nageait » 1 300 m et faisait 1 000 « sprints » par match (rapport GWP–CNM).
    ts = _smooth_segments(t, ok, max(3, int(round(fps * SMOOTH_S)) | 1))
    v = np.full(len(t), np.nan)
    dif = np.diff(ts, axis=0) * fps
    sp = np.hypot(dif[:, 0], dif[:, 1])
    v[1:] = np.where(ok[1:] & ok[:-1], sp, np.nan)
    v = np.where(v > SWIM_MAX_MS, np.nan, v)   # au-delà de la vitesse de nage possible : saut de piste
    dist = float(np.nansum(v) / fps)
    team = info["team"]
    att_r = attack_right_of_team[team]
    zones = {}
    half_att = 0
    for f in np.where(ok)[0]:
        side = att_r != bool(swapped[f]) if swapped is not None and f < len(swapped) else att_r
        prof, lat = zone_of(t[f, 0], t[f, 1], side, cfg)
        zones[prof] = zones.get(prof, 0) + 1
        xa = t[f, 0] if side else cfg.pool.length - t[f, 0]
        half_att += xa > cfg.pool.length / 2
    n_ok = max(ok.sum(), 1)
    n_sprints = count_sprints(v, fps)
    poss = int(np.sum(holder == pid))
    return {
        "joueuse": info["label"], "equipe": info["team_name"], "numero": info.get("number"),
        "nom": info.get("nom_officiel") or "",
        "temps_presence_s": round(present.sum() / fps, 1),
        # R47 : temps de jeu (dans l'eau, y compris hors du champ de la caméra, arrêts de jeu exclus)
        "temps_de_jeu_s": round(float(np.sum(info["jeu"])) / fps, 1) if info.get("jeu") is not None else None,
        "nb_sequences_presence": len(iv),
        "entrees_sorties": "; ".join(f"{s / fps:.1f}-{e / fps:.1f}s" for s, e in iv),
        "distance_m": round(dist, 1),
        "vitesse_moy_ms": round(float(np.nanmean(v)), 2) if np.isfinite(v).any() else None,
        "vitesse_max_ms": round(float(np.nanpercentile(v, 98)), 2) if np.isfinite(v).any() else None,
        "nb_sprints_>2ms": n_sprints,
        "pct_moitie_offensive": round(100 * half_att / n_ok, 1),
        **{f"pct_{k}": round(100 * c / n_ok, 1) for k, c in sorted(zones.items())},
        "temps_possession_s": round(poss / fps, 1),
    }, t, present


def heatmap(traj, present, cfg, cell=1.0, swapped=None):
    """``swapped`` (booléen par image, facultatif) : après la mi-temps, positions tournées de 180° pour que la carte
    reste dans l'orientation de la 1re mi-temps (P2-180 ; sinon une joueuse « occupait » les deux buts)."""
    L, W = cfg.pool.length, cfg.pool.width
    H = np.zeros((int(np.ceil(W / cell)), int(np.ceil(L / cell))))
    ok = present & np.isfinite(traj[:, 0])
    pts = traj.copy()
    if swapped is not None:
        sw = np.zeros(len(pts), bool)
        sw[:min(len(pts), len(swapped))] = np.asarray(swapped, bool)[:len(pts)]
        pts[sw, 0] = L - pts[sw, 0]
        pts[sw, 1] = W - pts[sw, 1]
    for x, y in pts[ok]:
        i, j = int(np.clip(y / cell, 0, H.shape[0] - 1)), int(np.clip(x / cell, 0, H.shape[1] - 1))
        H[i, j] += 1
    return H


def team_possession(holder, players, fps):
    """Possession par équipe. ``pct`` = part du temps où une porteuse est identifiée (pas du temps analysé) ;
    ``base_pct`` = part du temps analysé où la porteuse est identifiée, à afficher avec ``pct`` (P1-98 : un 60/40
    calculé sur 5 % du match était présenté comme la possession du match)."""
    out = {}
    for pid in holder[holder != -1]:
        tn = players[int(pid)]["team_name"]
        out[tn] = out.get(tn, 0) + 1
    tot = sum(out.values()) or 1
    base = round(100 * sum(out.values()) / len(holder), 1) if len(holder) else 0.0
    return {k: {"temps_s": round(v / fps, 1), "pct": round(100 * v / tot, 1), "base_pct": base} for k, v in out.items()}
