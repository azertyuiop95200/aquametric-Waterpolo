"""Calage du bassin sur le PLAN D'EAU vu dans toute la vidéo (R34, plan d'amélioration étape A).

Constat sur le match réel GWP – CNM : la calibration par la « ligne d'eau du bord opposé » se trompe (couleurs
prises sur des panneaux ou des plots), tout en annonçant une petite erreur. Ce n'est pas une preuve : 8 repères
pour 6 inconnues s'ajustent toujours bien.

Ici, la caméra est sur un trépied : les rotations entre images (calculées sur le décor, fiables) sont gardées ;
seuls restent à trouver, pour TOUTE la vidéo :
  * la rotation de chaque fenêtre de calibration par rapport au bassin (3 valeurs par fenêtre) ;
  * la position de la caméra (3 valeurs, commune) et un facteur de focale (1 valeur, commun) ;
  * les marges d'eau au-delà du terrain (gauche, droite, côté caméra, bord opposé).
Ces valeurs sont ajustées pour que le contour du plan d'eau projeté (25 × 20 m + marges) tombe sur le bord de
l'eau vu, sur des dizaines d'images réparties dans la vidéo. Le contour de l'eau est un repère indépendant de
la ligne d'eau colorée : il sert aussi de contrôle honnête (écart médian en pixels).

Le résultat garde la forme habituelle (CameraTrack / PiecewiseTrack) : rien ne change pour la suite.

ÉTAT (15/12/2026) : expérimental, pas encore branché dans l'analyse. Sur vidéo de synthèse (caméra fixe, une
seule vue) : erreur de 60-110 px ramenée à 2-13 px pour une calibration fausse de 4-6° ; une erreur de 12°
peut converger vers une fausse solution qui épouse quand même le bord de l'eau. À valider sur le banc d'images
réelles (bords + plots + buts, plusieurs orientations de la caméra) avant tout usage.
"""
from __future__ import annotations

import cv2
import os

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot, Slerp

from .calib_check import WORK_W, _Frame, _outline, _residuals, edge_error, iou
from .camera import Camera
from .video import open_video

# Repères réglementaires du terrain (World Aquatics) : plots ou plaques le long des deux bords, à la ligne de but
# (0 m), à 2 m, à 5 m, à 6 m et à mi-distance. Leur position le long du bassin fixe la longueur et l'origine
# du terrain, que le seul contour de l'eau laisse libres (marges d'eau inconnues derrière les buts).
MARKERS_X = (0.0, 2.0, 5.0, 6.0)
DECK_Y = 0.4            # plots posés au bord, juste au-delà de l'eau (m) : valeur de départ, ajustée
MARKER_CAP_PX = 12.0
REPAIR_MAX_PX = 9.0     # au-delà (bord de l'eau, image de 640 px), l'instant est déclaré non mesurable
SEG_STEP = 2.0          # m : contour en segments (une droite se projette en droite), peu de sommets suffisent
FOCAL_W = float(os.environ.get("AQUAMETRIC_FOCAL_W", "200"))   # focale de l'autocalibration (rotations) : fiable
GOOD_EDGE_PX = 6.0      # écart médian (image de 640 px) en dessous duquel le calage est jugé bon
CAP_PX = 30.0
MAX_MARKERS = 12
MARKER_W = float(__import__("os").getenv("AQUAMETRIC_MARKER_W", "4.0"))


def find_markers(bgr_small, water):
    """Plots colorés juste au-delà du bord de l'eau (bande de quelques pixels au-dessus et au-dessous de l'eau) :
    petites taches compactes très saturées. Renvoie un tableau (n, 2) de pixels (image réduite)."""
    h, w = water.shape
    hsv = cv2.cvtColor(bgr_small, cv2.COLOR_BGR2HSV)
    sat = cv2.inRange(hsv, (0, 120, 90), (179, 255, 255))
    notwater = cv2.bitwise_not(cv2.inRange(hsv, (65, 40, 50), (105, 255, 255)))
    sat = cv2.bitwise_and(sat, notwater)
    # bande du bord : les plots sont posés sur la plage, juste au-delà de l'eau ; sur le match réel ils sont
    # 10 à 25 px (image de 640) au-dessus du bord d'eau opposé. On cherche donc au-dessus de l'eau (bord opposé)
    # et en dessous (bord proche), sur une hauteur proportionnelle à l'image.
    reach = max(12, h // 10)
    up = np.zeros_like(water)
    up[:-reach] = water[reach:]
    down = np.zeros_like(water)
    down[reach:] = water[:-reach]
    band = cv2.bitwise_and(cv2.bitwise_or(cv2.dilate(water, np.ones((3, 3), np.uint8)), cv2.bitwise_or(
        cv2.max(up, water), cv2.max(down, water))), cv2.bitwise_not(water))
    band = cv2.bitwise_or(band, cv2.dilate(cv2.morphologyEx(water, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)),
                                            np.ones((5, 5), np.uint8)))
    sat = cv2.bitwise_and(sat, band)
    n, lab, st, cen = cv2.connectedComponentsWithStats(sat, 8)
    out = []
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        if 3 <= a <= 120 and bw <= 14 and bh <= 18 and a >= 0.35 * bw * bh and x > 1 and x + bw < w - 1:
            # un plot est posé sur la plage : autour, du gris clair peu saturé (pas un panneau publicitaire,
            # pas un spectateur)
            r = max(3, max(bw, bh))
            y0, y1, x0, x1 = max(0, y - r), min(h, y + bh + r), max(0, x - r), min(w, x + bw + r)
            ring = hsv[y0:y1, x0:x1].reshape(-1, 3)
            inside = (lab[y0:y1, x0:x1] == i).reshape(-1)
            ring = ring[~inside]
            if len(ring) < 8 or np.median(ring[:, 1]) > 60 or np.median(ring[:, 2]) < 130:
                continue
            if bh >= 5:
                # un plot est un cône : plus large en bas qu'en haut (écarte les logos ronds des panneaux,
                # ex. le « k » rouge de Komilfo pris pour un plot rouge sur le Q1 réel)
                blob = lab[y:y + bh, x:x + bw] == i
                k = max(1, bh // 3)
                top, bot = blob[:k].sum(1).mean(), blob[-k:].sum(1).mean()
                if bot < 1.2 * max(top, 1.0):
                    continue
            hue = float(np.median(hsv[lab == i][:, 0]))
            out.append([cen[i][0], cen[i][1], _hue_class(hue)])
    return np.array(out, float).reshape(-1, 3)


# couleur -> distances possibles depuis la ligne de but (règlement : rouge 2 m et 5 m, jaune 5-6 m, vert 6 m)
# Plots de Granville : rouge sur la ligne de but et à 2 m, jaune et vert à 5 et 6 m. Les essais d'attribution
# stricte (jaune 5/vert 6, ou l'inverse, ou jaune 6 seul) donnent tous moins d'images justes sur le banc réel
# (37 à 75 % contre 94 % pour Q1) : les deux couleurs restent possibles à 5 et à 6 m.
_COLOR_X = {0: (0.0, 2.0, 5.0), 1: (5.0, 6.0), 2: (5.0, 6.0), 3: MARKERS_X}


def _hue_class(h):
    if h <= 10 or h >= 165:
        return 0          # rouge
    if 15 <= h <= 38:
        return 1          # jaune / orange
    if 40 <= h <= 85:
        return 2          # vert
    return 3              # autre couleur : toutes les positions possibles


N_EDGE = 80


def undistort_points(pts, k1, w, h):
    """Points (n,2) de l'image (déformée par l'objectif) -> image idéale (sténopé). Modèle radial à un
    coefficient, rayon normalisé par la demi-largeur : p_d = c + (p_u - c)(1 + k1 r_u²)."""
    pts = np.asarray(pts, float)
    if not k1 or not len(pts):
        return pts
    c = np.array([w / 2.0, h / 2.0])
    d = (pts - c) / (w / 2.0)
    u = d.copy()
    for _ in range(6):
        u = d / (1.0 + k1 * (u ** 2).sum(-1, keepdims=True))
    return c + u * (w / 2.0)


def distort_points(pts, k1, w, h):
    pts = np.asarray(pts, float)
    if not k1 or not len(pts):
        return pts
    c = np.array([w / 2.0, h / 2.0])
    u = (pts - c) / (w / 2.0)
    return c + u * (1.0 + k1 * (u ** 2).sum(-1, keepdims=True)) * (w / 2.0)


_UNDIST_MAPS = {}


def undistort_image(img, k1):
    """Image redressée (objectif grand angle) pour un coefficient k1 donné ; cartes mises en cache."""
    if not k1:
        return img
    h, w = img.shape[:2]
    key = (w, h, round(float(k1), 5))
    if key not in _UNDIST_MAPS:
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        src = distort_points(np.stack([xs.ravel(), ys.ravel()], -1), k1, w, h).astype(np.float32)
        _UNDIST_MAPS.clear()
        _UNDIST_MAPS[key] = (src[:, 0].reshape(h, w), src[:, 1].reshape(h, w))
    mx, my = _UNDIST_MAPS[key]
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def track_k1(track):
    return float(((getattr(track, "quality", None) or {}).get("bassin") or {}).get("distorsion_k1") or 0.0)


def edge_points(fr):
    """Pixels du bord de l'eau vus (hors bords de l'image), N_EDGE au plus, répartis régulièrement."""
    if getattr(fr, "_edge_pts", None) is None:
        ys, xs = np.nonzero(fr.dist < 0.5)
        pts = np.c_[xs, ys].astype(float)
        if len(pts) > N_EDGE:
            pts = pts[np.linspace(0, len(pts) - 1, N_EDGE).astype(int)]
        fr._edge_pts = pts
    return fr._edge_pts


def _edge_residuals(cam, fr, outline, sc, k1=0.0):
    """Distance de chaque point du bord de l'eau VU au contour du bassin projeté (sens données -> modèle :
    un contour projeté hors de l'image ne peut pas « tricher »). Taille fixe N_EDGE."""
    obs = undistort_points(edge_points(fr), k1, fr.w, fr.h)
    out = np.full(N_EDGE, 0.0)
    if not len(obs):
        return out
    Xc = outline @ cam.R.T + cam.t
    ok = Xc[:, 2] > 0.2
    if ok.sum() < 4:
        out[:len(obs)] = CAP_PX
        return out
    # distance au contour projeté en SEGMENTS (et non aux points échantillonnés tous les 0,5 m : au fond du
    # bassin 0,5 m vaut 10 px et la distance aux points faisait des dents de scie de 5 px qui biaisaient
    # l'ajustement et créaient de faux minima)
    uv = np.full((len(outline), 2), np.nan)
    uv[ok] = cam.project(outline[ok]) * sc
    seg = (np.linalg.norm(np.diff(outline[:, :2], axis=0), axis=1) < 5.0) & ok[:-1] & ok[1:]
    A, B = uv[:-1][seg], uv[1:][seg]
    if not len(A):
        out[:len(obs)] = CAP_PX
        return out
    AB = B - A
    den = np.maximum((AB ** 2).sum(1), 1e-9)
    tt = np.clip(((obs[:, None, :] - A[None]) * AB[None]).sum(2) / den[None], 0, 1)
    Pp = A[None] + tt[..., None] * AB[None]
    d = np.sqrt(((obs[:, None, :] - Pp) ** 2).sum(2)).min(1)
    out[:len(obs)] = np.minimum(d, CAP_PX)
    return out


def goal_lines(track, L):
    """Lignes de but (x en m dans le repère du bassin) : calées par le plan d'eau si disponible, sinon les
    extrémités du bassin."""
    g = ((getattr(track, "quality", None) or {}).get("bassin") or {}).get("lignes_de_but_m")
    return (float(g[0]), float(g[1])) if g else (0.0, float(L))


def _cone_xs(L, cls, goals=None, cmap=None, side=None):
    """Positions (x, m) attendues des plots d'une couleur : celles APPRISES sur ce bassin (carte des plots,
    R36) si disponibles, sinon le règlement."""
    if cmap and str(int(cls)) in cmap:
        c = cmap[str(int(cls))]
        if side is None:
            return sorted(set(c.get("near", []) + c.get("far", [])))
        return list(c.get(side, []))
    base = _COLOR_X.get(int(cls), MARKERS_X)
    g0, g1 = goals if goals is not None else (0.0, L)
    return sorted(set([g0 + x for x in base] + [g1 - x for x in base] + ([(g0 + g1) / 2] if cls == 3 else [])))


def _marker_points(L, W, m, cls=3, goals=None, cmap=None):
    far = [[x, W + m[3] + DECK_Y, 0.15] for x in _cone_xs(L, cls, goals, cmap, "far" if cmap else None)]
    near = [[x, -m[2] - DECK_Y, 0.15] for x in _cone_xs(L, cls, goals, cmap, "near" if cmap else None)]
    return np.array(far + near, float).reshape(-1, 3)


def learn_cone_map(track, video, L, W, start_s, end_s, n=80, log=lambda *a: None):
    """Carte des plots de CE bassin : chaque plot vu sur des images bien calées est ramené sur la plage,
    regroupé par couleur et par côté ; les groupes vus souvent donnent la position réelle des plots (à
    Granville : vert à 5 m, jaune à 6 m, rouge sur la ligne de but, ce que le règlement seul ne dit pas)."""
    margins = tuple(((getattr(track, "quality", None) or {}).get("bassin") or {}).get("marges_eau_m") or (0, 0, 0.3, 0.3))
    pts = {}
    frames = sample_frames(video, np.linspace(start_s + 0.5, end_s - 0.5, n), k1=track_k1(track))
    used = 0
    for t, fr, sc in frames:
        if hasattr(track, "valid_at") and not track.valid_at(t):
            continue
        cam = track.camera_at(t)
        if edge_error(cam, fr, L, W, sc, margins) > GOOD_EDGE_PX:
            continue
        used += 1
        for x, y, c in getattr(fr, "markers", np.zeros((0, 3))):
            P = cam.backproject_to_height(np.array([x / sc, y / sc]), 0.15)
            if not np.all(np.isfinite(P)) or not (-1 < P[0] < L + 1):
                continue
            if W + margins[3] - 0.5 <= P[1] <= W + margins[3] + 2.0:
                side = "far"
            elif -margins[2] - 2.0 <= P[1] <= -margins[2] + 0.5:
                side = "near"
            else:
                continue
            pts.setdefault((int(c), side), []).append(float(P[0]))
    cmap = {}
    min_n = max(3, int(0.08 * used))
    for (c, side), xs in pts.items():
        xs = np.sort(np.array(xs))
        groups, cur = [], [xs[0]]
        for v in xs[1:]:
            if v - cur[-1] <= 0.6:
                cur.append(v)
            else:
                groups.append(cur)
                cur = [v]
        groups.append(cur)
        keep = [round(float(np.median(g)), 2) for g in groups if len(g) >= min_n]
        if keep:
            cmap.setdefault(str(c), {})[side] = keep
    log(f"carte des plots : {cmap} ({used} images)")
    return cmap


def _pieces(track):
    return list(track.pieces) if hasattr(track, "pieces") else [track]


def _piece_index(pieces, t):
    inside = [i for i, p in enumerate(pieces) if p.times[0] <= t <= p.times[-1]]
    if inside:
        return inside[0]
    mids = [(p.times[0] + p.times[-1]) / 2 for p in pieces]
    return int(np.argmin([abs(m - t) for m in mids]))


def _cam(base: Camera, Q, C, s):
    """Caméra corrigée : R' = R·Q (rotation du bassin pour la fenêtre), centre C, focale × s."""
    R = base.R @ Q
    K = base.K.copy()
    K[0, 0] *= s
    K[1, 1] *= s
    return Camera(K, R, -R @ C, base.image_size, base.reproj_error_px)


def sample_frames(video, times, scale_w=WORK_W, k1=0.0):
    cap = open_video(video)
    out = []
    fps = float(cap.get(5) or 0.0) or 25.0           # CAP_PROP_FPS
    pos = None                                       # index de la prochaine image lue
    try:
        for t in sorted(float(x) for x in times):
            k = int(round(t * fps))
            # Vitesse : se positionner (seek) décode depuis l'image clé précédente, soit jusqu'à plusieurs
            # secondes de vidéo à chaque fois. Pour un instant proche devant, on avance image par image
            # sans décoder (grab), bien plus rapide quand les instants sont serrés (réparation).
            if pos is not None and 0 <= k - pos <= int(4 * fps):
                while pos < k:
                    if not cap.grab():
                        break
                    pos += 1
            else:
                cap.set(1, k)                        # CAP_PROP_POS_FRAMES
                pos = k
            ok, fr = cap.read()
            pos += 1
            if not ok:
                continue
            if k1:
                fr = undistort_image(fr, k1)
            scale = scale_w / fr.shape[1]
            f = _Frame(fr, scale)
            if f.water > 0.08:                       # image où l'on voit vraiment de l'eau
                small = cv2.resize(fr, (f.w, f.h), interpolation=cv2.INTER_AREA)
                f.markers = find_markers(small, f.mask)
                # image grise réduite (décor au-dessus de l'eau) : mesure du panoramique entre deux images (R36)
                f.gray = cv2.cvtColor(cv2.resize(small, (f.w // 2, f.h // 2), interpolation=cv2.INTER_AREA),
                                      cv2.COLOR_BGR2GRAY)
                out.append((float(t), f, scale))
    finally:
        cap.release()
    return out


def fit_world(track, frames, L=25.0, W=20.0, log=lambda *a: None, center_hint=None):
    """Ajuste rotations de fenêtre, centre, focale et marges sur le bord de l'eau. Renvoie
    (nouvelle trajectoire, qualité) ; la trajectoire d'origine est rendue si rien n'est meilleur."""
    pieces = _pieces(track)
    np_ = len(pieces)
    idx = [_piece_index(pieces, t) for t, _, _ in frames]
    bases = [pieces[i].camera_at(t) for (t, _, _), i in zip(frames, idx)]
    outline_pts = _outline(L, W, 0.5, (0, 0, 0, 0))
    n_out = len(outline_pts)

    # R35 : la longueur du bassin est connue (paramètre « longueur du bassin ») : le plan d'eau va de x = 0 à
    # x = L, et les lignes de but (repères des plots 2/5/6 m) sont un peu en retrait, de g0 et g1. Laisser
    # libres les marges derrière les buts rendait l'échelle ambiguë (Q1 réel : 27,6 m d'eau trouvés pour un
    # bassin de 25 m, plots du fond décalés de près d'un mètre).
    pool_fixed = os.environ.get("AQUAMETRIC_POOL_FIXED", "1") != "0"
    use = list(range(len(frames)))

    def unpack(x):
        Qs = [Rot.from_rotvec(x[3 * k:3 * k + 3]).as_matrix() for k in range(np_)]
        C = x[3 * np_:3 * np_ + 3]
        s = float(np.exp(x[3 * np_ + 3]))
        m = (x[3 * np_ + 4], x[3 * np_ + 5], x[3 * np_ + 7], x[3 * np_ + 6])
        return Qs, C, s, m

    def k1_of(x):
        return float(x[3 * np_ + 8]) if fit_k1 else 0.0

    def water(m):
        """(marges du plan d'eau, lignes de but)"""
        if pool_fixed:
            return (0.0, 0.0, m[2], m[3]), (m[0], L - m[1])
        return m, (0.0, L)

    def res(x):
        Qs, C, s, m = unpack(x)
        wm, goals = water(m)
        pts = _outline(L, W, SEG_STEP, wm)
        out = []
        mks = {c: _marker_points(L, W, wm, c, goals, cmap_fit) for c in range(4)}
        for k in use:
            (t, fr, sc), i, b = frames[k], idx[k], bases[k]
            cam = _cam(b, Qs[i], C, s)
            out.append(_edge_residuals(cam, fr, pts, sc, k1_of(x)))
            obs = getattr(fr, "markers", None)
            if obs is not None and len(obs):
                obs = np.c_[undistort_points(obs[:, :2], k1_of(x), fr.w, fr.h), obs[:, 2]]
                d = np.full(len(obs), MARKER_CAP_PX)
                for c in range(4):
                    sel = obs[:, 2] == c
                    if not sel.any():
                        continue
                    mk = mks[c]
                    Xc = mk @ cam.R.T + cam.t
                    uv = cam.project(mk) * sc
                    ok = Xc[:, 2] > 0.5
                    if ok.any():
                        dd = np.linalg.norm(obs[sel, None, :2] - uv[ok][None, :, :], axis=2).min(1)
                        d[sel] = np.minimum(dd, MARKER_CAP_PX)
                padded = np.full(MAX_MARKERS, 0.0)
                padded[:min(len(d), MAX_MARKERS)] = MARKER_W * d[:MAX_MARKERS]
                out.append(padded)
            else:
                out.append(np.zeros(MAX_MARKERS))
        # garde-fous doux : caméra du côté proche, au-dessus de l'eau, focale proche de l'estimation
        # caméra sur une tribune ou un trépied : au moins 2 m au-dessus de l'eau
        pri = [3.0 * max(0.0, C[1] - 0.0), 3.0 * max(0.0, 2.0 - C[2]), FOCAL_W * x[3 * np_ + 3],
               # marges d'eau usuelles : ~1 m derrière les lignes de but, ~0,3 m le long des bords
               (0.1 if pool_fixed else 0.5) * (m[0] - (0.3 if pool_fixed else 1.0)), (0.1 if pool_fixed else 0.5) * (m[1] - (0.3 if pool_fixed else 1.0)),
               0.5 * (m[2] - 0.3), 0.5 * (m[3] - 0.3)]
        if fit_k1:
            pri.append(2.0 * x[3 * np_ + 8])
        if hint is not None:
            # même trépied pour tout le match : centre connu par un autre fichier déjà calé (Q2 réel : sans
            # lui, caméra trouvée à 0,7 m de haut et lignes de but à 17 m l'une de l'autre)
            pri += list(3.0 * (C - hint))
        return np.concatenate(out + [np.array(pri)])

    def score(x):
        Qs, C, s, m = unpack(x)
        wm = water(m)[0]
        e = [edge_error(_cam(b, Qs[i], C, s), fr, L, W, sc, wm) for (t, fr, sc), i, b in zip(frames, idx, bases)]
        return float(np.median(e))

    geo = center_hint if isinstance(center_hint, dict) else None
    cmap_fit = (geo or {}).get("plots")
    fit_k1 = os.environ.get("AQUAMETRIC_FIT_K1", "1") != "0"
    k1_hint = float((geo or {}).get("k1") or 0.0)
    if geo is not None:
        center_hint = geo.get("center")
    hint = None if center_hint is None else np.asarray(center_hint, float)
    C0 = np.asarray(track.center, float) if hint is None else hint.copy()
    x0 = np.r_[np.zeros(3 * np_), C0, 0.0, (0.3, 0.3) if pool_fixed else (1.0, 1.0), 0.5, 0.5]
    lo = np.r_[np.full(3 * np_, -0.6), [-15, -40, 2.0], -0.4, 0, 0, 0, 0]
    hi = np.r_[np.full(3 * np_, 0.6), [40, 5, 30], 0.4, 5, 5, 5, 5]
    if fit_k1:
        # R37 : déformation de l'objectif (grand angle) : sans elle, les plots des deux bouts du bassin ne
        # pouvaient pas tomber juste ensemble (Q1 réel : jaune à 5 m d'un côté, à 6 m de l'autre)
        x0 = np.r_[x0, k1_hint]
        lo = np.r_[lo, -0.35]
        hi = np.r_[hi, 0.35]
    e_before = score(x0)
    if hint is not None:
        # a priori dur : les a priori doux étaient noyés sous les centaines d'écarts au bord (Q2 réel : caméra
        # à 0,5 m de haut malgré eux)
        lo[3 * np_:3 * np_ + 3] = hint - [1.5, 1.5, 1.0]
        hi[3 * np_:3 * np_ + 3] = hint + [1.5, 1.5, 1.0]
        C0 = np.clip(C0, lo[3 * np_:3 * np_ + 3] + 1e-3, hi[3 * np_:3 * np_ + 3] - 1e-3)
        x0[3 * np_:3 * np_ + 3] = C0
    if geo is not None and pool_fixed and geo.get("goals") and geo.get("margins") and hint is not None:
        # R35 : même bassin et même trépied pour tout le match. La géométrie calée sur un autre quart (centre,
        # lignes de but, marges d'eau) est reprise telle quelle ; seules les orientations et le zoom sont
        # ajustés (Q2 réel : calée seule, sa géométrie partait à la dérive).
        g0, g1 = geo["goals"]
        mm = geo["margins"]
        fixed = np.r_[hint, np.nan, g0, L - g1, mm[3], mm[2]] if not fit_k1 else \
            np.r_[hint, np.nan, g0, L - g1, mm[3], mm[2], k1_hint if geo.get("k1") is not None else np.nan]
        for j, v in enumerate(fixed):
            if np.isfinite(v):
                lo[3 * np_ + j], hi[3 * np_ + j] = v - 0.02, v + 0.02
                x0[3 * np_ + j] = v
    starts = [x0]
    # départs multiples : la calibration d'origine peut être loin (lignes du bassin à côté du vrai bassin)
    for dy in (-0.25, 0.25):
        for dz in (-0.12, 0.12):
            x = x0.copy()
            for k in range(np_):
                x[3 * k:3 * k + 3] = Rot.from_euler("zx", [dy, dz]).as_rotvec()
            starts.append(x)
    for Cs in ([L / 2, -6.0, 4.0], [L / 2, -12.0, 8.0], [L / 2, -3.0, 2.5]):
        x = x0.copy()
        x[3 * np_:3 * np_ + 3] = Cs
        starts.append(x)
    def cost(x):
        r = res(x)
        return float(np.sum(np.where(np.abs(r) < 4.0, 0.5 * r ** 2, 4.0 * np.abs(r) - 8.0)))
    def solve(x, nfev):
        x = np.clip(x, lo + 1e-6, hi - 1e-6)
        try:
            return least_squares(res, x, bounds=(lo, hi), loss="soft_l1", f_scale=4.0, max_nfev=nfev,
                                 x_scale="jac").x
        except Exception as e:  # noqa: BLE001
            log(f"calage plan d'eau : départ abandonné ({e})")
            return None

    # 1) tous les départs sur une image sur trois (rapide), 2) les deux meilleurs affinés sur toutes les images
    use = list(range(0, len(frames), 3))
    cand = [(cost(x0), x0)]
    for x in starts:
        sx = solve(x, 60)
        if sx is not None:
            cand.append((cost(sx), sx))
    cand.sort(key=lambda c: c[0])
    use = list(range(len(frames)))
    best = (cost(x0), x0)
    c_before = best[0]
    for _, x in cand[:2]:
        sx = solve(x, 100)
        if sx is not None:
            c = cost(sx)
            if c < best[0]:
                best = (c, sx)
    c_after, xb = best
    # Une fenêtre peut rester loin (Q4 réel : deuxième fenêtre à 60 px) : rotation de cette seule fenêtre
    # recherchée à partir de plusieurs panoramiques/inclinaisons, le reste fixé.
    xb = xb.copy()
    Qs_, C_, s_, m_ = unpack(xb)
    wm_ = water(m_)[0]
    for k in range(np_):
        fk = [j for j in range(len(frames)) if idx[j] == k]
        if len(fk) < 2:
            continue

        def ek(x):
            Qk = Rot.from_rotvec(x[3 * k:3 * k + 3]).as_matrix()
            return float(np.median([edge_error(_cam(bases[j], Qk, C_, s_), frames[j][1], L, W, frames[j][2], wm_)
                                    for j in fk]))
        e0k = ek(xb)
        if e0k <= GOOD_EDGE_PX:
            continue
        use = fk
        bestk = (e0k, None)
        Q0 = Rot.from_rotvec(xb[3 * k:3 * k + 3]).as_matrix()

        def res_k(q, k=k):
            x = xb.copy()
            x[3 * k:3 * k + 3] = q
            return res(x)
        for yaw in (0.0, 0.08, -0.08, 0.16, -0.16, 0.3, -0.3):
            for tilt in (0.0, 0.05, -0.05):
                q0 = Rot.from_matrix(Q0 @ Rot.from_euler("zx", [yaw, tilt]).as_matrix()).as_rotvec()
                try:
                    sol = least_squares(res_k, q0, loss="soft_l1", f_scale=4.0, max_nfev=40)
                except Exception:  # noqa: BLE001
                    continue
                x = xb.copy()
                x[3 * k:3 * k + 3] = sol.x
                e = ek(x)
                if e < bestk[0]:
                    bestk = (e, x)
            if bestk[0] <= GOOD_EDGE_PX:
                break
        if bestk[1] is not None:
            log(f"calage plan d'eau : fenêtre {k + 1} reprise seule, écart {e0k:.1f} -> {bestk[0]:.1f} px")
            xb[3 * k:3 * k + 3] = bestk[1][3 * k:3 * k + 3]
    use = list(range(len(frames)))
    e_after = score(xb)
    Qs, C, s, m = unpack(xb)
    m, goals = water(m)
    ious = [iou(_cam(b, Qs[i], C, s), fr, L, W, sc, m) for (t, fr, sc), i, b in zip(frames, idx, bases)]
    quality = {"methode_bassin": "plan d'eau sur toute la vidéo", "images_controle": len(frames),
               "ecart_bord_avant_px": round(e_before, 1), "ecart_bord_px": round(e_after, 1),
               "iou_median": round(float(np.median(ious)), 3) if ious else None,
               "camera_m": [round(float(v), 1) for v in C], "focale_facteur": round(s, 3),
               "marges_eau_m": [round(float(v), 2) for v in m],
               "lignes_de_but_m": [round(float(v), 2) for v in goals],
               "plots_appris": cmap_fit,
               "distorsion_k1": round(k1_of(xb), 4),
               "verdict": "bon" if e_after <= GOOD_EDGE_PX else ("douteux" if e_after <= 2.5 * GOOD_EDGE_PX else "faux")}
    log(f"calage plan d'eau : écart au bord {e_before:.1f} -> {e_after:.1f} px, caméra {quality['camera_m']}, "
        f"focale ×{s:.3f}, verdict {quality['verdict']}")
    if c_after >= 0.9 * c_before:
        quality["applique"] = False
        return track, quality
    quality["applique"] = True
    new = []
    for k, p in enumerate(pieces):
        R = np.array([Rot.from_rotvec(r).as_matrix() @ Qs[k] for r in p.rotvecs])
        q = dict(p.quality)
        q["camera_m"] = quality["camera_m"]
        cp = type(p)(p.times.copy(), Rot.from_matrix(R).as_rotvec(), p.focals * s, C.copy(), p.image_size, q)
        new.append(cp)
    if hasattr(track, "pieces"):
        out = type(track)(new)
    else:
        out = new[0]
    out.quality = dict(getattr(out, "quality", {}) or {})
    out.quality["bassin"] = quality
    out.quality["erreur_bord_px"] = quality["ecart_bord_px"]
    return out, quality


def fit_track(track, video, L=25.0, W=20.0, start_s=0.0, end_s=None, n_frames=48, log=lambda *a: None,
              progress=None, center_hint=None):
    t0 = max(float(start_s), float(track.times[0]))
    t1 = float(end_s) if end_s is not None else float(track.times[-1])
    t1 = min(t1, float(track.times[-1]))
    times = np.linspace(t0 + 0.5, max(t0 + 0.5, t1 - 0.5), n_frames)
    if progress:
        progress(10, "Calage du bassin : lecture des images")
    frames = sample_frames(video, times)
    if len(frames) < 8:
        log("calage plan d'eau : trop peu d'images avec de l'eau visible")
        return track, {"methode_bassin": "non applicable", "images_controle": len(frames)}
    if progress:
        progress(40, "Calage du bassin sur le plan d'eau")
    return fit_world(track, frames, L, W, log, center_hint=center_hint)


def _marker_residuals(cam, fr, sc, L, W, m, goals=None, w=0.5, cmap=None):
    obs = getattr(fr, "markers", None)
    out = np.zeros(MAX_MARKERS)
    if obs is None or not len(obs):
        return out
    d = np.full(len(obs), MARKER_CAP_PX)
    for c in range(4):
        sel = obs[:, 2] == c
        if not sel.any():
            continue
        mk = _marker_points(L, W, m, c, goals, cmap)
        Xc = mk @ cam.R.T + cam.t
        ok = Xc[:, 2] > 0.5
        if ok.any():
            uv = cam.project(mk[ok]) * sc
            d[sel] = np.minimum(np.linalg.norm(obs[sel, None, :2] - uv[None, :, :], axis=2).min(1), MARKER_CAP_PX)
    out[:min(len(d), MAX_MARKERS)] = w * d[:MAX_MARKERS]
    return out


def repair_track(track, video, L=25.0, W=20.0, start_s=0.0, end_s=None, step_s=1.0, log=lambda *a: None,
                 progress=None):
    """R34 : réparation image par image. Lors d'un mouvement rapide de la caméra (contre-attaque suivie en
    panoramique), l'enchaînement des rotations décroche et le bassin projeté part en biais (vu sur le Q1 réel,
    t = 16-24 s). Toutes les `step_s` secondes, on mesure l'écart au bord de l'eau ; là où il est trop grand,
    la rotation et la focale de l'image sont recalées sur le bord de l'eau et les plots, en partant de l'image
    voisine juste. Les instants qui restent faux sont déclarés non mesurables (aucune position fausse)."""
    from .calib_check import CorrectedTrack
    margins = tuple((getattr(track, "quality", {}).get("bassin") or {}).get("marges_eau_m") or (1.0, 1.0, 0.3, 0.3))
    t0 = max(float(start_s), float(track.times[0]))
    t1 = min(float(end_s) if end_s is not None else float(track.times[-1]), float(track.times[-1]))
    outline = _outline(L, W, SEG_STEP, margins)
    goals = goal_lines(track, L)
    cmap = (((getattr(track, "quality", None) or {}).get("bassin") or {}).get("plots_appris"))
    k1 = track_k1(track)
    C = np.asarray(track.center, float)

    def fix(t, fr, sc, last_good):
        b = track.camera_at(t)
        b = Camera(b.K, b.R, -b.R @ C, b.image_size, b.reproj_error_px)
        e0 = edge_error(b, fr, L, W, sc, margins)
        dR, dlf, e = np.zeros(3), 0.0, e0
        if e0 > GOOD_EDGE_PX:
            starts = [b.R] if last_good is None else [last_good[0], b.R]
            if e0 > 20.0:      # très loin : quelques panoramiques autour de l'image (rotation verticale)
                starts += [b.R @ Rot.from_euler("z", a).as_matrix() for a in (0.08, -0.08, 0.16, -0.16)]
            best = None
            for R0 in starts:
                f0 = b.K[0, 0] if last_good is None else last_good[1]
                x0 = np.r_[Rot.from_matrix(R0 @ b.R.T).as_rotvec(), np.log(f0 / b.K[0, 0])]

                def res(x):
                    R = Rot.from_rotvec(x[:3]).as_matrix() @ b.R
                    K = b.K.copy()
                    K[0, 0] *= np.exp(x[3])
                    K[1, 1] *= np.exp(x[3])
                    cam = Camera(K, R, -R @ C, b.image_size)
                    return np.r_[_edge_residuals(cam, fr, outline, sc), _marker_residuals(cam, fr, sc, L, W, margins, goals, cmap=cmap),
                                 20.0 * (x[3] - x0[3])]
                try:
                    sol = least_squares(res, x0, loss="soft_l1", f_scale=4.0, max_nfev=80)
                except Exception:  # noqa: BLE001
                    continue
                R = Rot.from_rotvec(sol.x[:3]).as_matrix() @ b.R
                K = b.K.copy()
                K[0, 0] *= np.exp(sol.x[3])
                K[1, 1] *= np.exp(sol.x[3])
                e1 = edge_error(Camera(K, R, -R @ C, b.image_size), fr, L, W, sc, margins)
                if best is None or e1 < best[0]:
                    best = (e1, sol.x)
            if (best is None or best[0] > GOOD_EDGE_PX) and e0 > 2 * GOOD_EDGE_PX:
                # R35 : fenêtre entière fausse (Q2 et Q4 réels) : recherche globale de l'orientation de cette
                # image (panoramique ±40°, inclinaison, zoom), notée sur le bord de l'eau et les plots, puis
                # affinage des trois meilleures.
                # référence : regard vers le centre du bassin depuis le trépied, sans roulis ; la caméra balaie
                # tout le bassin (Q2 réel : but de gauche en plein cadre), d'où ±70° de panoramique
                fwd = np.array([L / 2, W / 2, 0.0]) - C
                fwd /= np.linalg.norm(fwd)
                right = np.cross(fwd, [0.0, 0.0, 1.0])
                right /= np.linalg.norm(right)
                Rref = np.array([right, np.cross(fwd, right), fwd])
                fref = last_good[1] if last_good is not None else b.K[0, 0]
                grid = []
                for yaw in np.arange(-1.2, 1.201, 0.05):
                    Ry = Rref @ Rot.from_euler("z", yaw).as_matrix()
                    for tilt in (-0.15, -0.08, 0.0, 0.08, 0.15):
                        Rt = Rot.from_euler("x", tilt).as_matrix() @ Ry
                        for fk in (0.65, 0.8, 1.0, 1.25, 1.55):
                            K = b.K.copy()
                            K[0, 0] = K[1, 1] = fref * fk
                            cam = Camera(K, Rt, -Rt @ C, b.image_size)
                            r = np.r_[_edge_residuals(cam, fr, outline, sc),
                                      _marker_residuals(cam, fr, sc, L, W, margins, goals, cmap=cmap)]
                            grid.append((float(np.sum(np.minimum(np.abs(r), 8.0))), Rt, fref * fk))
                grid.sort(key=lambda g: g[0])
                for _, Rt, f in grid[:4]:
                    x0 = np.r_[Rot.from_matrix(Rt @ b.R.T).as_rotvec(), np.log(f / b.K[0, 0])]

                    def res2(x, x0=x0):
                        R = Rot.from_rotvec(x[:3]).as_matrix() @ b.R
                        K = b.K.copy()
                        K[0, 0] *= np.exp(x[3])
                        K[1, 1] *= np.exp(x[3])
                        cam = Camera(K, R, -R @ C, b.image_size)
                        return np.r_[_edge_residuals(cam, fr, outline, sc),
                                     _marker_residuals(cam, fr, sc, L, W, margins, goals, cmap=cmap), 5.0 * (x[3] - x0[3])]
                    try:
                        sol = least_squares(res2, x0, loss="soft_l1", f_scale=4.0, max_nfev=80)
                    except Exception:  # noqa: BLE001
                        continue
                    R = Rot.from_rotvec(sol.x[:3]).as_matrix() @ b.R
                    K = b.K.copy()
                    K[0, 0] *= np.exp(sol.x[3])
                    K[1, 1] *= np.exp(sol.x[3])
                    e1 = edge_error(Camera(K, R, -R @ C, b.image_size), fr, L, W, sc, margins)
                    if best is None or e1 < best[0]:
                        best = (e1, sol.x)
            if best is not None and best[0] < 0.5 * e0:
                dR, dlf, e = best[1][:3], float(best[1][3]), best[0]
        Rn = Rot.from_rotvec(dR).as_matrix() @ b.R
        # contrôle indépendant par les plots : bord de l'eau juste mais plots à plus d'un mètre = l'image a
        # glissé le long du bassin (vue serrée où seul le bord opposé est visible) -> non mesurable
        from .bench import marker_error
        K = b.K.copy()
        K[0, 0] *= np.exp(dlf)
        K[1, 1] *= np.exp(dlf)
        mk = marker_error(Camera(K, Rn, -Rn @ C, b.image_size), fr, sc, L, W, margins, goals, cmap=cmap)
        if mk is not None and mk > 1.0:
            e = max(e, 99.0)
        return dR, dlf, e, e0, (Rn, b.K[0, 0] * np.exp(dlf))

    rows = {}                                  # t -> (dR, dlf, e, e0)

    t_start = __import__("time").time()
    budget = float(os.environ.get("AQUAMETRIC_REPAIR_BUDGET_S", "0") or 0) or max(120.0, 0.5 * (t1 - t0))

    def run(times, label):
        frames = sample_frames(video, times, k1=k1)
        last_good = None
        for k, (t, fr, sc) in enumerate(frames):
            prev = [r for tt, r in rows.items() if tt < t and r[2] <= GOOD_EDGE_PX]
            if prev and last_good is None:
                last_good = max(((tt, r) for tt, r in rows.items() if tt < t and r[2] <= GOOD_EDGE_PX))[1][4]
            if __import__("time").time() - t_start > budget:
                # budget de temps dépassé (calibration de base très fausse) : plus de recherche ; l'instant
                # garde la calibration de base s'il est juste, sinon il est déclaré non mesurable
                bb = track.camera_at(t)
                bb = Camera(bb.K, bb.R, -bb.R @ C, bb.image_size, bb.reproj_error_px)
                e0 = edge_error(bb, fr, L, W, sc, margins)
                dR, dlf, e, cam = np.zeros(3), 0.0, (e0 if e0 <= GOOD_EDGE_PX else 99.0), (bb.R, bb.K[0, 0])
            else:
                dR, dlf, e, e0, cam = fix(t, fr, sc, last_good)
            rows[round(float(t), 3)] = (dR, dlf, e, e0, cam)
            if e <= GOOD_EDGE_PX:
                last_good = cam
            if progress and k % 20 == 0:
                progress(int(100 * k / max(1, len(frames))), f"{label} : {k}/{len(frames)}")

    run(np.arange(t0 + 0.25, t1, step_s), "Contrôle de la calibration")
    # Un panoramique rapide peut décrocher entre deux contrôles : autour de chaque image recalée ou fausse,
    # contrôle resserré tous les quarts de seconde.
    ts = sorted(rows)
    extra = set()
    for a, c in zip(ts[:-1], ts[1:]):
        ra, rc = rows[a], rows[c]
        if max(ra[3], rc[3]) > GOOD_EDGE_PX:
            extra.update(np.round(np.arange(a + step_s / 4, c - 1e-6, step_s / 4), 3).tolist())
    extra -= set(ts)
    if extra:
        run(np.array(sorted(extra)), "Contrôle resserré")
    # Vérification ENTRE les contrôles : la correction est interpolée d'un contrôle au suivant ; si la
    # calibration de base est saccadée (Q2 réel), l'instant intermédiaire peut être faux alors que les deux
    # contrôles sont justes. Milieux vérifiés (3 niveaux, jusqu'à ~0,1 s) et recalés si besoin.
    for _level in range(3):
        if __import__("time").time() - t_start > budget:
            break
        kt_ = sorted(rows)
        tmp = CorrectedTrack(track, kt_, [rows[t][0] for t in kt_], [rows[t][1] for t in kt_],
                             [1.0] * len(kt_), C, {}, [0.0] * len(kt_))
        mids = []
        for a, c in zip(kt_[:-1], kt_[1:]):
            if c - a < 0.1:
                continue
            da = Rot.from_rotvec(rows[a][0]) * Rot.from_rotvec(rows[c][0]).inv()
            if da.magnitude() > 0.005 or max(rows[a][3], rows[c][3]) > GOOD_EDGE_PX or rows[a][2] > GOOD_EDGE_PX \
                    or rows[c][2] > GOOD_EDGE_PX:
                mids.append(round((a + c) / 2, 3))
        if not mids:
            break
        bad = [t for t, fr, sc in sample_frames(video, np.array(mids), k1=k1)
               if edge_error(tmp.camera_at(t), fr, L, W, sc, margins) > GOOD_EDGE_PX]
        if not bad:
            break
        run(np.array(bad), "Vérification entre les contrôles")
    kt = sorted(rows)
    rv = [rows[t][0] for t in kt]
    lf = [rows[t][1] for t in kt]
    errs = [rows[t][2] for t in kt]
    ious = [1.0 if e <= REPAIR_MAX_PX else 0.0 for e in errs]
    n_fix = sum(1 for t in kt if rows[t][3] > GOOD_EDGE_PX and rows[t][2] < rows[t][3])
    n_bad = sum(1 for e in errs if e > GOOD_EDGE_PX)
    n = max(1, len(kt))
    quality = {**(getattr(track, "quality", None) or {}),
               "controle": "réparation image par image", "images": len(kt), "corrigees": n_fix,
               "budget_depasse": bool(__import__("time").time() - t_start > budget),
               "non_mesurable_pct": round(100 * n_bad / n, 1), "seuil_px": REPAIR_MAX_PX,
               "fiable_pct": round(100 * (1 - n_bad / n), 1)}
    log(f"réparation : {n_fix} image(s) recalée(s), {n_bad} encore fausse(s) sur {len(kt)}")
    return CorrectedTrack(track, kt, rv, lf, ious, C, quality, errs), quality


class GoalFrameTrack:
    """Trajectoire vue dans le repère du TERRAIN : x = 0 sur la première ligne de but (calée par les plots),
    x = longueur du terrain sur la seconde. Le calage, lui, est fait dans le repère du bassin (0 à la longueur
    d'eau) ; les statistiques (distance au but, zones 2/5/6 m) doivent partir des vraies lignes de but."""

    def __init__(self, track, dx):
        self.track, self.dx = track, float(dx)
        self.image_size = track.image_size
        self.center = np.asarray(track.center, float) - [self.dx, 0.0, 0.0]
        self.times = getattr(track, "times", None)
        self.quality = dict(getattr(track, "quality", {}) or {})
        self.quality["repere"] = f"terrain (lignes de but), décalage {self.dx:.2f} m depuis le bord de l'eau"

    def camera_at(self, t):
        c = self.track.camera_at(t)
        return Camera(c.K, c.R, c.t + c.R @ np.array([self.dx, 0.0, 0.0]), c.image_size, c.reproj_error_px)

    def valid_at(self, t):
        v = getattr(self.track, "valid_at", None)
        return True if v is None else v(t)

    def to_dict(self):
        return self.track.to_dict()


def calibrate_world(track, video, L, W, start_s, end_s, log=lambda *a: None, progress=None, center_hint=None):
    """Chaîne complète (R35) : calage du bassin sur le plan d'eau et les plots, puis réparation image par
    image. Renvoie (trajectoire dans le repère du bassin, lignes de but, qualité)."""
    p = progress or (lambda *a: None)
    fitted, q = fit_track(track, video, L, W, start_s, end_s, n_frames=40, log=log,
                          progress=lambda k, m: p(int(k * 0.6), m), center_hint=center_hint)
    if not q.get("applique") or q.get("verdict") == "faux":
        raise RuntimeError(f"calage du bassin non retenu ({q.get('verdict')})")
    fixed, q2 = repair_track(fitted, video, L, W, start_s, end_s, log=log,
                             progress=lambda k, m: p(60 + int(k * 0.4), m))
    return fixed, goal_lines(fitted, L), {**q, "reparation": {k: v for k, v in q2.items() if k in (
        "images", "corrigees", "non_mesurable_pct", "seuil_px", "fiable_pct")}}


# ---------------------------------------------------------------------------------------------------------------
# R36 : calibration par IMAGES CLÉS ABSOLUES, sans calibration de base.
# Le bassin et le trépied sont connus (géométrie du match : centre, lignes de but, marges d'eau, focale typique).
# Chaque image clé (toutes les secondes) est orientée directement sur le bord de l'eau et les plots, en partant de
# l'image clé précédente (suivi) ou, si elle est perdue, d'une recherche globale. Entre deux images clés,
# l'orientation est interpolée ; les milieux sont vérifiés et recalés là où la caméra a bougé vite.
# ---------------------------------------------------------------------------------------------------------------

def match_geometry(track, L):
    """Géométrie du match tirée d'une trajectoire calée (R35/R36) : centre, lignes de but, marges, focale."""
    q = (getattr(track, "quality", None) or {})
    bq = q.get("bassin") or (q.get("controle_eau") or {}).get("bassin") or {}
    if not bq.get("lignes_de_but_m") or not bq.get("marges_eau_m"):
        return None
    ts = np.linspace(float(track.times[0]), float(track.times[-1]), 25)
    f = float(np.median([track.camera_at(t).K[0, 0] for t in ts]))
    return {"center": [float(v) for v in np.asarray(track.center, float)], "goals": list(bq["lignes_de_but_m"]),
            "margins": list(bq["marges_eau_m"]), "focal": f, "image_size": list(track.image_size),
            "plots": bq.get("plots_appris"), "k1": bq.get("distorsion_k1")}


def _look_at_pool(C, L, W):
    fwd = np.array([L / 2, W / 2, 0.0]) - C
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    return np.array([right, np.cross(fwd, right), fwd])


def _pan_shift(fa, fb):
    """Décalage horizontal (px de l'image de travail) du décor au-dessus de l'eau entre deux images
    (corrélation de phase), ou None s'il n'est pas mesurable."""
    ga, gb = getattr(fa, "gray", None), getattr(fb, "gray", None)
    if ga is None or gb is None or ga.shape != gb.shape:
        return None
    h = ga.shape[0]
    rows = []
    for fr in (fa, fb):
        top = getattr(fr, "top", None)
        if top is None:
            m = cv2.resize(fr.mask, (ga.shape[1], h), interpolation=cv2.INTER_NEAREST)
            frac = (m > 0).mean(1)
            top = int(np.argmax(frac > 0.3)) if (frac > 0.3).any() else h
        rows.append(top)
    band = min(rows) - 2
    if band < 12:
        return None
    a = ga[:band].astype(np.float32)
    b = gb[:band].astype(np.float32)
    win = cv2.createHanningWindow((a.shape[1], a.shape[0]), cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(a, b, win)
    if resp < 0.08 or abs(dx) > 0.4 * a.shape[1]:
        return None
    return 2.0 * dx            # image grise à la moitié de l'image de travail


def _end_residuals(cam, fr, sc, L, W, margins, n=24, cap=20.0):
    """R49 : sens modèle -> image pour les deux BOUTS du bassin (murs derrière les buts). Le bord de l'eau vu
    ne disait pas où l'on est le long du bassin (une image recalée « collait » au bord en glissant de 2 à 3 m :
    ligne de but tracée sur la plage, test de l'utilisatrice) : chaque point du mur projeté dans l'image doit
    tomber sur un bord d'eau vu (distance au bord le plus proche, plafonnée)."""
    out = np.zeros(2 * n)
    k = 0
    for x in (-margins[0], L + margins[1]):
        pts = np.c_[np.full(n, x), np.linspace(-margins[2], W + margins[3], n), np.zeros(n)]
        Xc = pts @ cam.R.T + cam.t
        ok = Xc[:, 2] > 0.5
        uv = np.full((n, 2), np.nan)
        uv[ok] = cam.project(pts[ok]) * sc
        for i in range(n):
            u, v = uv[i]
            if np.isfinite(u) and 3 <= u < fr.w - 3 and 3 <= v < fr.h - 3:
                out[k + i] = min(float(fr.dist[int(v), int(u)]), cap)
        k += n
    return out


# un mètre d'écart moyen aux plots vaut 3 px d'écart au bord pour départager les solutions (R49)
MARKER_SCORE_PX_PER_M = 3.0
GOOD_SCORE = 3.0         # calage jugé juste : < 3 px de bord + plots à moins de ~0,3 m (R49)


def _frame_score(e, mk, fr):
    """Score d'un calage (plus petit = meilleur) : écart au bord (px) + écart aux plots (m, 3 px par m). Des
    plots vus dont AUCUN ne retombe sur la plage le long du bassin signalent une solution fausse (vue miroir,
    Q2 image 20500) : comptés comme 2 m d'écart."""
    seen = getattr(fr, "markers", None)
    mk_s = mk if mk is not None else (2.0 if seen is not None and len(seen) >= 2 else 0.0)
    return float(e) + MARKER_SCORE_PX_PER_M * min(float(mk_s), 2.0)


def _solve_frame(fr, sc, C, size, R0, f0, L, W, outline, margins, goals, search=False, f_ref=None, yaw_prior=None,
                 cmap=None, end_w=0.0, exhaustive=False):
    """Orientation et focale d'une image (centre fixé). Renvoie (R, f, écart au bord px, écart plots m).
    exhaustive (R49) : essaie TOUS les départs et garde le meilleur au score bord + plots. Sans cela, une image
    dont le départ « collait » déjà au bord (< 3 px) gardait une solution glissée de 2 à 3 m le long du bassin
    (ligne de but tracée sur la plage, Q2 image 13419) alors qu'une solution meilleure en bord ET en plots
    existait."""
    from .bench import marker_error
    w, h = size

    def cam_of(R, f):
        K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
        return Camera(K, R, -R @ C, tuple(size))

    starts = []
    if R0 is not None:
        starts.append((R0, f0))
    if search or R0 is None:
        fr_ = f_ref or f0
        Rref = _look_at_pool(C, L, W)
        grid = []
        for yaw in np.arange(-1.2, 1.201, 0.05):
            Ry = Rref @ Rot.from_euler("z", yaw).as_matrix()
            for tilt in (-0.15, -0.08, 0.0, 0.08, 0.15):
                Rt = Rot.from_euler("x", tilt).as_matrix() @ Ry
                for fk in (0.65, 0.8, 1.0, 1.25, 1.55):
                    cam = cam_of(Rt, fr_ * fk)
                    r = np.r_[_edge_residuals(cam, fr, outline, sc), _marker_residuals(cam, fr, sc, L, W, margins, goals, cmap=cmap)]
                    grid.append((float(np.sum(np.minimum(np.abs(r), 8.0))), Rt, fr_ * fk))
        grid.sort(key=lambda g: g[0])
        starts += [(g[1], g[2]) for g in grid[:4]]
    best = None
    for Rs, fs in starts:
        def res(x, Rs=Rs, fs=fs):
            R = Rot.from_rotvec(x[:3]).as_matrix() @ Rs
            cam = cam_of(R, fs * np.exp(x[3]))
            pri = [5.0 * x[3]]
            if yaw_prior is not None:
                # panoramique mesuré sur le décor depuis l'image clé voisine : seul le bord opposé ne dit pas où
                # l'on est le long du bassin (glissement de 2 à 4 m vu sur Q2)
                Rr, a = yaw_prior
                yaw = Rot.from_matrix(Rr.T @ R).as_rotvec()[2]
                pri += [3.0 * fs * sc * (yaw - a)] * 3
            # plots pesés comme au calage du bassin (MARKER_W) : avec 0,5 ils ne pesaient rien face aux 80 points
            # du bord et l'image glissait de 0,5 à 0,9 m le long du bassin (Q1, R36)
            ends = end_w * _end_residuals(cam, fr, sc, L, W, margins) if end_w else []
            return np.r_[_edge_residuals(cam, fr, outline, sc),
                         _marker_residuals(cam, fr, sc, L, W, margins, goals, w=MARKER_W, cmap=cmap), pri, ends]
        try:
            sol = least_squares(res, np.zeros(4), loss="soft_l1", f_scale=4.0, max_nfev=60)
        except Exception:  # noqa: BLE001
            continue
        R = Rot.from_rotvec(sol.x[:3]).as_matrix() @ Rs
        f = fs * float(np.exp(sol.x[3]))
        e = edge_error(cam_of(R, f), fr, L, W, sc, margins)
        if exhaustive:
            mk = marker_error(cam_of(R, f), fr, sc, L, W, margins, goals, cmap=cmap)
            # des plots vus dont AUCUN ne retombe sur la plage le long du bassin : solution fausse (vue miroir,
            # Q2 image 20500), comptée comme 2 m d'écart
            score = _frame_score(e, mk, fr)
            if best is None or score < best[3]:
                best = (R, f, e, score, mk)
            continue
        if best is None or e < best[2]:
            best = (R, f, e)
        if e <= GOOD_EDGE_PX * 0.5:
            break
    if best is None:
        return None, None, 99.0, None
    if exhaustive:
        return best[0], best[1], best[2], best[4]
    mk = marker_error(cam_of(best[0], best[1]), fr, sc, L, W, margins, goals, cmap=cmap)
    return best[0], best[1], best[2], mk


def keyframe_calibrate(video, L, W, geo, start_s, end_s, step_s=1.0, log=lambda *a: None, progress=None):
    """Calibration complète d'un fichier par images clés absolues (R36). Renvoie une trajectoire avec
    valid_at(t) (CorrectedTrack sur une CameraTrack d'images clés)."""
    import time as _time
    from .autocalib import CameraTrack
    from .calib_check import CorrectedTrack
    C = np.asarray(geo["center"], float)
    goals = tuple(geo["goals"])
    margins = tuple(geo["margins"])
    f_ref = float(geo["focal"])
    cmap = geo.get("plots")
    k1 = float(geo.get("k1") or 0.0)
    cap = open_video(video)
    size = (int(cap.get(3)), int(cap.get(4)))
    dur = float(cap.get(7) or 0) / float(cap.get(5) or 25.0)
    cap.release()
    t1 = min(float(end_s), dur) if dur > 0 else float(end_s)
    t0 = float(start_s)
    outline = _outline(L, W, SEG_STEP, margins)
    t_start = _time.time()
    budget = float(os.environ.get("AQUAMETRIC_REPAIR_BUDGET_S", "0") or 0) or max(150.0, 0.5 * (t1 - t0))
    rows = {}            # t -> (R, f, e_bord, ok)

    def good(e, mk):
        return e <= GOOD_EDGE_PX and (mk is None or mk <= 1.0)

    grays = {}           # t -> image (décor) des images clés justes, pour mesurer le panoramique

    def nearest_good(t):
        cand = [(abs(tt - t), tt) for tt, r in rows.items() if r[3]]
        return (min(cand)[1], rows[min(cand)[1]]) if cand else (None, None)

    def yaw_from_shift(Rr, f, dx_work, sc):
        """Panoramique (rad, autour de la verticale du trépied) qui décale l'image de dx pixels."""
        cam0 = Camera(np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1.0]]), Rr, -Rr @ C, tuple(size))
        P = C + Rr.T @ np.array([0.0, 0.0, 20.0])
        eps = 1e-3
        R1 = Rr @ Rot.from_euler("z", eps).as_matrix()
        cam1 = Camera(cam0.K, R1, -R1 @ C, tuple(size))
        du = (cam1.project(P[None])[0, 0] - cam0.project(P[None])[0, 0]) / eps
        return (dx_work / sc) / du if abs(du) > 1e-6 else None

    def solve_times(times, label):
        frames = sample_frames(video, times, k1=k1)
        for k, (t, fr, sc) in enumerate(frames):
            tref, ref = nearest_good(t)
            over = _time.time() - t_start > budget
            prior = None
            R0 = ref[0] if ref else None
            if ref is not None and abs(t - tref) <= 1.1 and tref in grays:
                dx = _pan_shift(grays[tref], fr)
                if dx is not None:
                    a = yaw_from_shift(ref[0], ref[1], dx, sc)
                    if a is not None and abs(a) < 0.6:
                        prior = (ref[0], a)
                        R0 = ref[0] @ Rot.from_euler("z", a).as_matrix()
            R, f, e, mk = _solve_frame(fr, sc, C, size, R0, ref[1] if ref else f_ref, L, W, outline, margins, goals,
                                       search=False, f_ref=f_ref, yaw_prior=prior, cmap=cmap) if ref else (None, None, 99.0, None)
            if not good(e, mk) and not over:
                R2, f2, e2, mk2 = _solve_frame(fr, sc, C, size, R, f or f_ref, L, W, outline, margins, goals,
                                               search=True, f_ref=f_ref, cmap=cmap)
                if R2 is not None and (R is None or (good(e2, mk2) and not good(e, mk)) or e2 < e):
                    R, f, e, mk = R2, f2, e2, mk2
            if R is not None:
                rows[round(float(t), 3)] = (R, f, e, good(e, mk))
                if good(e, mk) and getattr(fr, "gray", None) is not None:
                    # mémoire : seulement l'image grise réduite et la hauteur du bord de l'eau
                    from types import SimpleNamespace
                    m = cv2.resize(fr.mask, (fr.gray.shape[1], fr.gray.shape[0]), interpolation=cv2.INTER_NEAREST)
                    frac = (m > 0).mean(1)
                    grays[round(float(t), 3)] = SimpleNamespace(
                        gray=fr.gray, top=int(np.argmax(frac > 0.3)) if (frac > 0.3).any() else fr.gray.shape[0])
            if progress and k % 20 == 0:
                progress(int(100 * (_time.time() - t_start) / max(budget, 1)), f"{label} : {k}/{len(frames)}")

    solve_times(np.arange(t0 + 0.25, t1, step_s), "Images clés")
    for _level in range(3):          # milieux entre images clés : là où la caméra a tourné vite ou une clé est fausse
        if _time.time() - t_start > budget:
            break
        kt = sorted(rows)
        mids = []
        for a, c in zip(kt[:-1], kt[1:]):
            if c - a < 0.12:
                continue
            ra, rc = rows[a], rows[c]
            ang = Rot.from_matrix(ra[0] @ rc[0].T).magnitude()
            if not (ra[3] and rc[3]) or ang > np.radians(1.5) or abs(np.log(ra[1] / rc[1])) > 0.03:
                mids.append(round((a + c) / 2, 3))
        if not mids:
            break
        solve_times(np.array(mids), "Vérification entre images clés")
    kt = sorted(rows)
    if len(kt) < 2:
        raise RuntimeError("calibration par images clés impossible (bassin introuvable)")
    goodt = [t for t in kt if rows[t][3]]
    if not goodt:
        raise RuntimeError("calibration par images clés : aucune image juste")

    def pick(t):
        # image clé fausse : orientation de l'image juste la plus proche (elle ne tire pas l'interpolation des
        # voisines ; l'instant reste non mesurable)
        return rows[t] if rows[t][3] else rows[min(goodt, key=lambda g: abs(g - t))]
    Rs = np.array([pick(t)[0] for t in kt])
    fs = np.array([pick(t)[1] for t in kt])
    errs = np.array([rows[t][2] if rows[t][3] else 99.0 for t in kt])
    n_ok = int(sum(rows[t][3] for t in kt))
    bassin = {"methode_bassin": "géométrie du match (R36)", "camera_m": [round(float(v), 2) for v in C],
              "marges_eau_m": list(margins), "lignes_de_but_m": list(goals), "verdict": "bon",
              "plots_appris": cmap, "distorsion_k1": k1}
    base = CameraTrack(np.array(kt), Rot.from_matrix(Rs).as_rotvec(), fs, C, size,
                       {"methode": "images clés absolues (R36)", "bassin": bassin})
    check = {"controle": "images clés absolues", "images": len(kt), "fiable_pct": round(100 * n_ok / len(kt), 1),
             "non_mesurable_pct": round(100 * (1 - n_ok / len(kt)), 1), "seuil_px": REPAIR_MAX_PX,
             "duree_s": round(_time.time() - t_start, 1), "bassin": bassin,
             "budget_depasse": bool(_time.time() - t_start > budget)}
    log(f"images clés : {len(kt)}, justes {check['fiable_pct']} %, {check['duree_s']} s")
    return CorrectedTrack(base, kt, np.zeros((len(kt), 3)), np.zeros(len(kt)),
                          [1.0 if e <= REPAIR_MAX_PX else 0.0 for e in errs], C, check, errs)


def refine_keyframes(track, video, L, W, scale_w=1280, chunk=24, log=lambda *a: None, progress=None,
                     budget_s=1800.0, stop=None, exhaustive=False):
    """R49 : affinage des images clés à plus haute résolution (1280 px au lieu de 640). Le calage R36 se
    contente d'un écart médian de 6 à 9 px sur une image de 640 px, soit 18 à 27 px sur la vidéo : les lignes
    tracées sur l'image paraissaient décalées (test de l'utilisatrice). Chaque image clé repart de son
    orientation et de sa focale et se recale sur le bord de l'eau et les plots (2 m rouge, 5 m jaune, 6 m vert)
    vus à 1280 px ; on garde le nouveau calage seulement s'il colle mieux. Lit la vidéo par paquets (mémoire)."""
    import time as _time
    base = track.base
    if not (hasattr(base, "rotvecs") and hasattr(base, "focals")) or len(base.times) != len(track.kt):
        raise RuntimeError("affinage : calibration par images clés (R36) attendue")
    bq = (getattr(base, "quality", {}) or {}).get("bassin") or {}
    margins = tuple(bq.get("marges_eau_m") or (0.0, 0.0, 0.0, 0.0))
    goals = tuple(bq.get("lignes_de_but_m") or (0.0, float(L)))
    cmap = bq.get("plots_appris")
    k1 = float(bq.get("distorsion_k1") or 0.0)
    C = np.asarray(base.center, float)
    size = tuple(base.image_size)
    outline = _outline(L, W, SEG_STEP, margins)
    kt = np.asarray(track.kt, float)
    rv = np.array(base.rotvecs, float)
    fs = np.array(base.focals, float)
    errs = np.array(track.errs, float)
    k640 = 640.0 / scale_w
    t0 = _time.time()
    n_better = n_done = 0
    for a in range(0, len(kt), chunk):
        if _time.time() - t0 > budget_s or (stop is not None and stop()):
            break
        idx = list(range(a, min(len(kt), a + chunk)))
        frames = sample_frames(video, kt[idx], scale_w=scale_w, k1=k1)
        pos = {round(float(t), 3): i for i, t in zip(idx, kt[idx])}
        for t, fr, sc in frames:
            i = pos.get(round(float(t), 3))
            if i is None:
                continue
            R0 = Rot.from_rotvec(rv[i]).as_matrix()
            if exhaustive:
                # R49 : recherche complète (tous les départs), départagée par bord + plots ; on garde la nouvelle
                # solution si son score est meilleur que celui de l'image clé actuelle mesuré sur la même image
                w_, h_ = size
                cam0 = Camera(np.array([[fs[i], 0, w_ / 2], [0, fs[i], h_ / 2], [0, 0, 1.0]]), R0, -R0 @ C, size)
                e0 = edge_error(cam0, fr, L, W, sc, margins)
                from .bench import marker_error
                mk0 = marker_error(cam0, fr, sc, L, W, margins, goals, cmap=cmap)
                n_done += 1
                if _frame_score(e0, mk0, fr) <= GOOD_SCORE:
                    continue                     # déjà juste (bord + plots) : pas de recherche coûteuse
                n_done -= 1
                R, f, e, mk = _solve_frame(fr, sc, C, size, R0, fs[i], L, W, outline, margins, goals,
                                           search=True, f_ref=fs[i], cmap=cmap, exhaustive=True)
                n_done += 1
                if R is not None and _frame_score(e, mk, fr) < _frame_score(e0, mk0, fr) - 0.2:
                    rv[i] = Rot.from_matrix(R).as_rotvec()
                    fs[i] = f
                    errs[i] = e * k640
                    n_better += 1
                continue
            R, f, e, mk = _solve_frame(fr, sc, C, size, R0, fs[i], L, W, outline, margins, goals,
                                       search=False, f_ref=fs[i], cmap=cmap)
            n_done += 1
            if R is not None and e * k640 < errs[i] - 0.3 and (mk is None or mk <= 1.0):
                rv[i] = Rot.from_matrix(R).as_rotvec()
                fs[i] = f
                errs[i] = e * k640
                n_better += 1
        del frames
        if progress:
            progress(int(100 * min(1.0, (a + chunk) / len(kt))), f"Affinage de la calibration : {min(len(kt), a + chunk)}/{len(kt)}")
    base.rotvecs, base.focals = rv, fs
    if hasattr(base, "_slerp"):
        del base._slerp
    track.errs = errs
    thr = float(track.check.get("seuil_px", REPAIR_MAX_PX))
    track.ious = np.where(errs <= thr, 1.0, 0.0)
    ok = float(np.mean(errs <= thr)) if len(errs) else 0.0
    track.check = dict(track.check, affinage_1280={"images": n_done, "ameliorees": n_better,
                                                   "fiable_pct": round(100 * ok, 1),
                                                   "ecart_median_px_640": round(float(np.median(errs)), 2),
                                                   "duree_s": round(_time.time() - t0, 1)})
    track.quality["controle_eau"] = track.check
    log(f"affinage 1280 px : {n_better}/{n_done} images clés améliorées, écart médian "
        f"{np.median(errs):.2f} px (640), fiable {100 * ok:.1f} %")
    return track


def densify_keyframes(track, video, L, W, scale_w=1280, min_deg=0.6, min_dlogf=0.05, bad_score=4.0, depth=3,
                      log=lambda *a: None, progress=None, budget_s=3600.0, stop=None):
    """R49 : ajoute des images clés là où la caméra bouge vite. Les images clés (1 par seconde) étaient justes
    mais, entre deux, la caméra zoomait et tournait (focale 3700 -> 5800 px en 1 s, Q2 vers 223,6 s) :
    l'interpolation traçait la ligne de but 3 m à côté (test de l'utilisatrice). Pour chaque intervalle où la
    caméra a bougé, on contrôle l'image du milieu ; si le calage interpolé est mauvais (bord + plots), on la
    recale (recherche complète) et on l'ajoute comme image clé, puis on recommence sur chaque moitié."""
    import time as _time
    from .bench import marker_error
    base = track.base
    if not (hasattr(base, "rotvecs") and hasattr(base, "focals")) or len(base.times) != len(track.kt):
        raise RuntimeError("densification : calibration par images clés (R36) attendue")
    if np.any(np.abs(np.asarray(track.rotvecs)).sum(1) > 0) or np.any(np.asarray(track.logfs) != 0):
        raise RuntimeError("densification : corrections relatives non nulles (non prévu)")
    bq = (getattr(base, "quality", {}) or {}).get("bassin") or {}
    margins = tuple(bq.get("marges_eau_m") or (0.0, 0.0, 0.0, 0.0))
    goals = tuple(bq.get("lignes_de_but_m") or (0.0, float(L)))
    cmap = bq.get("plots_appris")
    k1 = float(bq.get("distorsion_k1") or 0.0)
    C = np.asarray(base.center, float)
    size = tuple(base.image_size)
    w_, h_ = size
    outline = _outline(L, W, SEG_STEP, margins)
    k640 = 640.0 / scale_w
    kts = {float(t): (np.asarray(r, float), float(f), float(e)) for t, r, f, e in
           zip(base.times, base.rotvecs, base.focals, track.errs)}

    def cam_of(R, f):
        return Camera(np.array([[f, 0, w_ / 2], [0, f, h_ / 2], [0, 0, 1.0]]), R, -R @ C, size)

    def interp(ta, tb, t):
        ra, fa, _ = kts[ta]
        rb, fb, _ = kts[tb]
        a = (t - ta) / (tb - ta)
        R = Slerp([0.0, 1.0], Rot.from_rotvec([ra, rb]))([a]).as_matrix()[0]
        return R, float(np.exp((1 - a) * np.log(fa) + a * np.log(fb)))

    times0 = sorted(kts)
    todo = []
    for ta, tb in zip(times0[:-1], times0[1:]):
        ra, fa, _ = kts[ta]
        rb, fb, _ = kts[tb]
        ang = np.degrees(np.linalg.norm((Rot.from_rotvec(rb) * Rot.from_rotvec(ra).inv()).as_rotvec()))
        if ang > min_deg or abs(np.log(fb / fa)) > min_dlogf:
            todo.append((ta, tb, 0))
    n_flag, n_checked, n_added = len(todo), 0, 0
    log(f"densification : {n_flag} intervalles où la caméra bouge")
    t0 = _time.time()
    i_done = 0
    while todo:
        if _time.time() - t0 > budget_s or (stop is not None and stop()):
            break
        ta, tb, d = todo.pop(0)
        if d == 0:
            i_done += 1
        tm = 0.5 * (ta + tb)
        frs = sample_frames(video, [tm], scale_w=scale_w, k1=k1)
        if not frs:
            continue
        _, fr, sc = frs[0]
        tm = float(frs[0][0])
        n_checked += 1
        Ri, fi = interp(ta, tb, tm)
        ci = cam_of(Ri, fi)
        ei = edge_error(ci, fr, L, W, sc, margins)
        mi = marker_error(ci, fr, sc, L, W, margins, goals, cmap=cmap)
        si = _frame_score(ei, mi, fr)
        if si > bad_score:
            # rapide d'abord : un seul recalage depuis la caméra interpolée ; la recherche complète (≈ 10 fois
            # plus lente) seulement si ce recalage ne suffit pas
            R, f, e, mk = _solve_frame(fr, sc, C, size, Ri, fi, L, W, outline, margins, goals, search=False,
                                       f_ref=fi, cmap=cmap)
            if R is None or _frame_score(e, mk, fr) > bad_score:
                R, f, e, mk = _solve_frame(fr, sc, C, size, Ri, fi, L, W, outline, margins, goals, search=True,
                                           f_ref=fi, cmap=cmap, exhaustive=True)
            if R is not None and _frame_score(e, mk, fr) < si - 0.5:
                kts[tm] = (Rot.from_matrix(R).as_rotvec(), float(f), float(e) * k640)
                n_added += 1
                if d + 1 < depth:
                    todo[0:0] = [(ta, tm, d + 1), (tm, tb, d + 1)]
        del frs, fr
        if progress and n_checked % 5 == 0:
            progress(int(100 * i_done / max(1, n_flag)),
                     f"Images clés ajoutées : {n_added} ({i_done}/{n_flag} intervalles contrôlés)")
    ts = np.array(sorted(kts), float)
    base.times = ts
    base.rotvecs = np.array([kts[t][0] for t in ts], float)
    base.focals = np.array([kts[t][1] for t in ts], float)
    if hasattr(base, "_slerp"):
        del base._slerp
    errs = np.array([kts[t][2] for t in ts], float)
    track.kt = ts.copy()
    track.times = base.times
    track.rotvecs = np.zeros((len(ts), 3))
    track.logfs = np.zeros(len(ts))
    track.errs = errs
    thr = float(track.check.get("seuil_px", REPAIR_MAX_PX))
    track.ious = np.where(errs <= thr, 1.0, 0.0)
    track.check = dict(track.check, densification={"intervalles_mobiles": n_flag, "controles": n_checked,
                                                   "ajoutees": n_added, "images_cles": int(len(ts)),
                                                   "termine": not todo,
                                                   "duree_s": round(_time.time() - t0, 1)})
    track.quality["controle_eau"] = track.check
    log(f"densification : {n_added} images clés ajoutées ({n_checked} contrôles, {n_flag} intervalles mobiles)")
    return track
