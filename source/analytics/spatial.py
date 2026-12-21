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
MIN_BLOCK = 3            # joueuses de champ suivies au minimum pour mesurer un bloc (1-2 : largeur/surface nulles)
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
        # P1-92 : une image où 1 ou 2 joueuses seulement sont suivies donne un « bloc » de largeur/surface ~0 qui tirait
        # les moyennes vers le bas : ces images sont exclues des mesures de bloc (pas du marquage ni des 6 m).
        shapes = [r[team] for r in rows if r[team] and r[team]['n'] >= MIN_BLOCK]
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
                         timeline=[(r['t'], r[team]['cx'], r[team]['etirement']) for r in rows
                                   if r[team] and r[team]['n'] >= MIN_BLOCK])
    return res


def _smooth(v, k):
    """Moyenne glissante centrée, bords répétés (un remplissage par zéros tirait les extrémités vers x=0, y=0 et
    créait de faux déplacements de plusieurs mètres en début/fin de piste)."""
    if k <= 1:
        return np.asarray(v, float)
    left, right = (k - 1) // 2, k // 2
    padded = np.pad(np.asarray(v, float), (left, right), mode='edge')
    return np.convolve(padded, np.ones(k) / k, 'valid')


def _median3(v):
    """P1-707 : médiane glissante sur 3 positions, avant la moyenne glissante. Une position aberrante isolée (tête mal
    projetée, reflet, détection voisine sur une image) entrait pour 1/3 dans chaque moyenne de 3 positions et créait
    un faux pic de vitesse tenu ~1 s. Sonde de bout en bout (import réel, 150 s, pas 0,5 s, vérité 0,73 m/s) : vitesse
    max 0,84 / 0,92 -> 0,82 / 0,82 m/s, distances inchangées (564 / 564 -> 563 / 563 m pour 574). Une suite monotone
    (nage en ligne droite, sprint) est laissée intacte par une médiane : les vrais sprints restent mesurés."""
    v = np.asarray(v, float)
    if len(v) < 3:
        return v
    p = np.pad(v, 1, mode='edge')
    return np.median(np.stack([p[:-2], p[1:-1], p[2:]]), axis=0)


JUMP_TOL = 1.0          # m : marge de bruit de détection tolérée au-delà de MAX_SPEED*dt avant de couper la piste


GAP_S = 1.0              # s : trou toléré entre deux positions d'une piste (une image manquée au pas 0,5 s)


def max_gap_s(step_s):
    """P1-700 : trou toléré entre deux positions consécutives d'une piste. Au pas 1 s (« plus rapide », page Suivi),
    UNE seule image manquée faisait un trou de 2 s : la piste était coupée, le pas perdu, et une piste de 11 s passait
    sous 10 s et disparaissait de la « distance suivie » (sonde passage 384 : 36 m affichés pour 42 m suivis). Une image
    manquée est tolérée aux pas proposés (0,2 / 0,5 / 1 s ; le contrôle de vitesse reste appliqué sur ce pas). Une piste
    dont les images sont RÉGULIÈREMENT espacées de plus d'1 s n'est pas « une image manquée » : 1 s, comme avant (P1-94)."""
    step = float(step_s or 0.0)
    return (max(GAP_S, 2.0 * step) if step <= GAP_S + 1e-6 else GAP_S) + 1e-6


def _segments(a, max_gap=GAP_S):
    """P1-292 : coupe une piste aux sauts impossibles et aux trous (> ``max_gap``) mesurés sur les positions BRUTES.
    Lisser avant de rejeter étalait un changement d'identité (saut de 6 m en un pas) sur plusieurs pas « plausibles » :
    les 6 m étaient comptés en distance et en sprint, sans aucun rejet. Renvoie (segments, nombre de pas coupés)."""
    dt = np.diff(a[:, 0])
    dd = np.hypot(np.diff(a[:, 1]), np.diff(a[:, 2]))
    cut = (dt > max_gap) | (dd > MAX_SPEED * np.maximum(dt, 0) + JUMP_TOL)
    bounds = [0] + [i + 1 for i in np.flatnonzero(cut)] + [len(a)]
    return [a[lo:hi] for lo, hi in zip(bounds, bounds[1:])], int(cut.sum())


SMOOTH_S = 1.0           # s : fenêtre de lissage des positions (en temps, quel que soit le pas d'analyse)


def smooth_window(dt_s):
    """P1-640 : nombre impair d'images couvrant ~``SMOOTH_S``. La fenêtre fixe de 5 images valait 1 s au pas 0,2 s
    mais 2 s au pas 0,5 s de la page Suivi : les trajectoires étaient arrondies et les distances sous-estimées
    (banc synthétique : -4,5 % sur 2 min, -7,7 % sur 24 s ; -2 % avec ~1 s)."""
    if not dt_s or dt_s <= 0:
        return 5
    n = max(1, int(round(SMOOTH_S / dt_s)))
    return n if n % 2 else n + 1


SUSTAINED_S = 1.0        # s : la vitesse max est la meilleure vitesse moyenne tenue sur au moins 1 s


def sustained_s(step_s):
    """P1-701 : durée minimale de tenue de la vitesse max. Aux pas 0,2 / 0,5 s, les positions sont lissées sur ~1 s puis
    la vitesse est tenue ≥ 1 s. Au pas 1 s, la fenêtre de lissage vaut 1 image (aucun lissage) : « tenue ≥ 1 s » = UN
    seul pas, dominé par le bruit (banc, vérité 0,73 m/s, bruit 10 cm : 1,21 m/s au pas 1 s contre 0,94–0,97 aux pas
    0,2 / 0,5 s ; 20 cm : 1,69 contre 1,21–1,24). La tenue couvre donc au moins 2 pas (2 s au pas 1 s : 0,96 / 1,43) ;
    un vrai sprint de 2 s à 2 m/s reste mesuré 2,0. Pas ≤ 0,5 s : inchangé (1 s)."""
    step = float(step_s or 0.0)
    return max(SUSTAINED_S, 2.0 * step) if 0 < step <= 1.0 + 1e-6 else SUSTAINED_S


# P1-703 : un pas qui enjambe une image manquée (toléré depuis P1-700) compte dans la distance, mais pas dans la vitesse
# max ni les sprints. Sonde passage 387 (2 parties de 150 s, pas 1 s) : la piste anonyme passait d'une joueuse à sa
# voisine pendant l'image manquée -> 2,5 m « en 2 s » = 1,25 m/s affichés pour 0,73 m/s vrais (l'autre équipe, mêmes
# trajectoires : 0,97). Le pas reste au plus ``NOMINAL_STEP_FACTOR`` × le pas médian de la piste.
NOMINAL_STEP_FACTOR = 1.5


def _away_from_gaps(nominal, half):
    """P1-705 : pas nominaux qui ne « voient » pas un pas enjambant une image manquée à travers le lissage.

    P1-703 retirait de la vitesse max le seul pas qui enjambe le trou ; mais la moyenne glissante (fenêtre de
    ``2 × half + 1`` positions) étale le changement d'identité de piste survenu pendant le trou sur les ``half`` pas de
    chaque côté. Sonde passage 388 (300 s, pas 0,5 s, sans simulation) : 0,96 / 1,05 m/s affichés pour 0,73 m/s vrais,
    les deux maxima sur des croisements de joueuses avec une image manquée. Ces pas restent dans la distance."""
    out = np.asarray(nominal, bool).copy()
    if half <= 0:
        return out
    for g in np.flatnonzero(~out):
        out[max(0, g - half):g + half + 1] = False
    return out


def _sustained_max(v, dt, ok, hold=None):
    """P1-641 : vitesse max = meilleure vitesse MOYENNE sur ≥ ``hold`` (1 s par défaut) de pas valides consécutifs. Le
    maximum d'un seul pas suivait surtout le bruit de détection (banc synthétique, vérité 0,73 m/s : 1,34 m/s avec 10 cm
    de bruit au pas 0,2 s, 1,78 avec 20 cm). Piste sans tenue continue suffisante : maximum des pas valides (seule
    mesure disponible)."""
    if not ok.any():
        return None
    hold = SUSTAINED_S if hold is None else hold
    best = None
    n = len(v)
    for i in range(n):
        dist = dur = 0.0
        for j in range(i, n):
            if not ok[j]:
                break
            dist += v[j] * dt[j]; dur += dt[j]
            if dur >= hold - 1e-9:
                best = max(best or 0.0, dist / dur)
                break
    return float(best) if best is not None else float(v[ok].max())


def track_physics(tracks, smooth=None):
    """tracks : {track_id: {'team':, 'label': opt, 'points': [(t, x, y), ...]}} en mètres.
    Coupure aux sauts impossibles / trous (positions brutes), lissage par moyenne glissante dans chaque segment,
    rejet des vitesses impossibles, sprints >= 1 s (un sprint ne traverse pas une coupure).
    ``smooth`` : taille de fenêtre imposée (images) ; absente = ~1 s selon le pas médian de la piste (P1-640).
    """
    out = {}
    for tid, tr in tracks.items():
        pts = sorted(tr['points'])
        if len(pts) < 3:
            continue
        a = np.asarray(pts, float)
        step = float(np.median(np.diff(a[:, 0])))
        gap = max_gap_s(step)
        segs, cuts = _segments(a, gap)
        win = smooth or smooth_window(step)
        vs, dts, oks, nominal, rejets = [], [], [], [], cuts
        for seg in segs:
            if len(seg) < 2:
                continue
            k = min(win, len(seg))
            xs, ys = _smooth(_median3(seg[:, 1]), k), _smooth(_median3(seg[:, 2]), k)
            dt = np.diff(seg[:, 0]); dd = np.hypot(np.diff(xs), np.diff(ys))
            ok = (dt > 0) & (dt <= gap)
            v = np.where(ok, dd / np.where(dt > 0, dt, 1), 0)
            ok &= v <= MAX_SPEED
            rejets += int((~ok).sum())
            vs.append(v); dts.append(dt); oks.append(ok)
            nominal.append(_away_from_gaps(dt <= NOMINAL_STEP_FACTOR * step + 1e-6, (k - 1) // 2))
            # pas fictif non valide entre deux segments : coupe le sprint en cours
            vs.append(np.zeros(1)); dts.append(np.zeros(1)); oks.append(np.zeros(1, bool))
            nominal.append(np.zeros(1, bool))
        v = np.concatenate(vs) if vs else np.zeros(0)
        dt = np.concatenate(dts) if dts else np.zeros(0)
        ok = np.concatenate(oks) if oks else np.zeros(0, bool)
        dist = float((v * dt)[ok].sum()); dur = float(dt[ok].sum())
        bands = {name: float(dt[ok & (v >= lo) & (v < hi)].sum()) for lo, hi, name in SPEED_BANDS}
        peak_ok = ok & (np.concatenate(nominal) if nominal else np.zeros(0, bool))
        sprints, run = 0, 0.0
        for s, d, o in zip(v, dt, peak_ok):
            if o and s >= SPRINT_SPEED:
                run += d
            else:
                sprints += run >= 1.0; run = 0.0
        sprints += run >= 1.0
        out[tid] = dict(team=tr['team'], label=tr.get('label'), duree_s=dur, distance_m=dist,
                        vitesse_moy=dist / dur if dur else None,  # P1-94 : aucun pas valide = non mesuré, pas 0 m/s
                        vitesse_max=_sustained_max(v, dt, peak_ok if peak_ok.any() else ok, sustained_s(step)),
                        # vitesse de pointe robuste : 95e centile des vitesses valides (le maximum touche le plafond
                        # de rejet à cause du bruit de suivi)
                        vitesse_p95=float(np.percentile(v[ok], 95)) if ok.sum() >= 20 else None,
                        sprints=int(sprints), bandes=bands, rejets=rejets)
    return out
