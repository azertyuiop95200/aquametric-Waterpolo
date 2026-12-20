"""Statistiques spatiales et physiques à partir de positions en mètres.

Entrée par image : {'t': s, 'players': [{'team': 'A'|'B', 'x': m, 'y': m, 'track_id': opt, 'gk': bool}]}
Les gardiennes (gk=True) sont exclues des indicateurs de bloc d'équipe.
"""
from collections import defaultdict
from math import hypot

import numpy as np

from analytics.pool import Pool

MAX_SPEED = 3.0          # m/s : au-delà = saut de piste, rejeté (sprint élite ~2,0-2,3 m/s)
SPRINT_SPEED = 1.6       # m/s
SPEED_BANDS = [(0, .5, 'marche/arrêt'), (.5, 1.0, 'nage lente'), (1.0, 1.6, 'nage active'), (1.6, 9, 'sprint')]


def _hull_area(pts):
    if len(pts) < 3:
        return 0.0
    import cv2
    return float(cv2.contourArea(cv2.convexHull(np.asarray(pts, np.float32))))


def team_shape(points):
    """Bloc d'équipe : largeur, profondeur, surface couverte, étirement."""
    if not points:
        return None
    a = np.asarray(points, float)
    c = a.mean(axis=0)
    return dict(n=len(a), cx=float(c[0]), cy=float(c[1]),
                profondeur=float(np.ptp(a[:, 0])), largeur=float(np.ptp(a[:, 1])),
                surface=_hull_area(a), etirement=float(np.linalg.norm(a - c, axis=1).mean()))


def frame_metrics(frame, pool, attack):
    """attack : {'A': 'droite', 'B': 'gauche'} = but ATTAQUÉ par chaque équipe."""
    out = {'t': frame['t']}
    by = defaultdict(list)
    for p in frame['players']:
        if not p.get('gk') and pool.inside(p['x'], p['y']):
            by[p['team']].append((p['x'], p['y']))
    for team in ('A', 'B'):
        out[team] = team_shape(by[team])
    # Supériorité numérique locale : dans la zone 6 m de chaque but
    for team, goal in attack.items():
        opp = 'B' if team == 'A' else 'A'
        att = sum(pool.depth_from_goal(x, goal) <= 6 for x, _ in by[team])
        dfn = sum(pool.depth_from_goal(x, goal) <= 6 for x, _ in by[opp])
        out[f'{team}_6m'] = (att, dfn)
    # Marquage : distance de chaque joueuse à l'adversaire la plus proche
    for team in ('A', 'B'):
        opp = by['B' if team == 'A' else 'A']
        out[f'{team}_marquage'] = [min(hypot(x - u, y - v) for u, v in opp) for x, y in by[team]] if opp else []
    return out


def orient_frames(frames, pool, halftime_s):
    """Changement de côté à la mi-temps : les images après ``halftime_s`` (seconde vidéo) sont retournées
    (x -> L - x, y -> W - y) pour que chaque équipe attaque toujours le même but que dans la 1re mi-temps.
    Sans instant de mi-temps connu (None), les images sont rendues telles quelles."""
    if halftime_s is None:
        return frames
    out = []
    for f in frames:
        if f['t'] >= halftime_s:
            f = dict(f, players=[dict(p, x=pool.length - p['x'], y=pool.width - p['y']) for p in f['players']])
        out.append(f)
    return out


def heatmap(frames, pool, team, cell=1.0):
    nx, ny = int(np.ceil(pool.length / cell)), int(np.ceil(pool.width / cell))
    g = np.zeros((ny, nx))
    for f in frames:
        for p in f['players']:
            if p['team'] == team and not p.get('gk') and pool.inside(p['x'], p['y'], 0):
                g[min(ny - 1, int(p['y'] / cell)), min(nx - 1, int(p['x'] / cell))] += 1
    return g / g.sum() if g.sum() else g


def player_heatmaps(tracks, pool, halftime_s=None, cell=1.0):
    """Carte de présence de chaque joueuse identifiée (étiquette numérotée, gardiennes exclues), orientée comme les
    cartes d'équipe (côtés échangés après la mi-temps). Renvoie {(équipe, numéro): (grille normalisée, nb points)}."""
    nx, ny = int(np.ceil(pool.length / cell)), int(np.ceil(pool.width / cell))
    out = {}
    for tr in tracks.values():
        lab = str(tr.get('label') or '')
        num = ''.join(ch for ch in lab if ch.isdigit())
        if not num or '?' in lab or lab.startswith('G'):
            continue
        key = (tr['team'], str(int(num)))
        g, n = out.get(key, (np.zeros((ny, nx)), 0))
        for t, x, y in tr['points']:
            if halftime_s is not None and t >= halftime_s:
                x, y = pool.length - x, pool.width - y
            if pool.inside(x, y, 0):
                g[min(ny - 1, int(y / cell)), min(nx - 1, int(x / cell))] += 1
                n += 1
        out[key] = (g, n)
    return {k: (g / g.sum() if g.sum() else g, n) for k, (g, n) in out.items()}


def summarize_frames(frames, pool, attack):
    rows = [frame_metrics(f, pool, attack) for f in frames]
    res = {}
    for team in ('A', 'B'):
        shapes = [r[team] for r in rows if r[team]]
        if not shapes:
            res[team] = None
            continue
        def stat(k):
            v = np.array([s[k] for s in shapes])
            return dict(moy=float(v.mean()), p10=float(np.percentile(v, 10)), p90=float(np.percentile(v, 90)))
        sup = [r[f'{team}_6m'] for r in rows if f'{team}_6m' in r]
        marq = [d for r in rows for d in r[f'{team}_marquage']]
        res[team] = dict(images=len(shapes), largeur=stat('largeur'), profondeur=stat('profondeur'),
                         surface=stat('surface'), etirement=stat('etirement'),
                         joueuses_6m_att=float(np.mean([a for a, _ in sup])) if sup else None,
                         sup_num_6m=float(np.mean([a > d for a, d in sup])) if sup else None,
                         distance_adv_moy=float(np.mean(marq)) if marq else None,
                         libres_2m=float(np.mean([d > 2 for d in marq])) if marq else None,
                         timeline=[(r['t'], r[team]['cx'], r[team]['etirement']) for r in rows if r[team]])
    return res


def _smooth(v, k):
    """Moyenne glissante centrée, bords répétés (un remplissage par zéros tirait les extrémités vers x=0, y=0 et
    créait de faux déplacements de plusieurs mètres en début/fin de piste)."""
    if k <= 1:
        return np.asarray(v, float)
    left, right = (k - 1) // 2, k // 2
    padded = np.pad(np.asarray(v, float), (left, right), mode='edge')
    return np.convolve(padded, np.ones(k) / k, 'valid')


def track_physics(tracks, smooth=5):
    """tracks : {track_id: {'team':, 'label': opt, 'points': [(t, x, y), ...]}} en mètres.
    Lissage par moyenne glissante, rejet des vitesses impossibles, sprints >= 1 s.
    """
    out = {}
    for tid, tr in tracks.items():
        pts = sorted(tr['points'])
        if len(pts) < 3:
            continue
        a = np.asarray(pts, float)
        k = min(smooth, len(a))
        xs, ys = _smooth(a[:, 1], k), _smooth(a[:, 2], k)
        dt = np.diff(a[:, 0]); dd = np.hypot(np.diff(xs), np.diff(ys))
        ok = (dt > 0) & (dt <= 1.0)
        v = np.where(ok, dd / np.where(dt > 0, dt, 1), 0)
        ok &= v <= MAX_SPEED
        dist = float(dd[ok].sum()); dur = float(dt[ok].sum())
        bands = {name: float(dt[ok & (v >= lo) & (v < hi)].sum()) for lo, hi, name in SPEED_BANDS}
        sprints, run = 0, 0.0
        for s, d, o in zip(v, dt, ok):
            if o and s >= SPRINT_SPEED:
                run += d
            else:
                sprints += run >= 1.0; run = 0.0
        sprints += run >= 1.0
        out[tid] = dict(team=tr['team'], label=tr.get('label'), duree_s=dur, distance_m=dist,
                        vitesse_moy=dist / dur if dur else 0.0, vitesse_max=float(v[ok].max()) if ok.any() else 0.0,
                        # vitesse de pointe robuste : 95e centile des vitesses valides (le maximum touche le plafond
                        # de rejet à cause du bruit de suivi)
                        vitesse_p95=float(np.percentile(v[ok], 95)) if ok.sum() >= 20 else None,
                        sprints=int(sprints), bandes=bands, rejets=int((~ok).sum()))
    return out
