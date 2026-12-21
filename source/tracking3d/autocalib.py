"""Calibration AUTOMATIQUE pour une caméra qui panoramique et zoome (trépied fixe).

Principe (aucun clic) :
1. Recalage image à image sur le décor fixe (panneaux, tribune, bord du bassin) : points ORB
   hors de l'eau, homographies RANSAC. Une caméra qui pivote sur son trépied relie deux images
   par une homographie exacte H = K2 R K1^-1, quelle que soit la profondeur des objets.
2. Ajustement global (moindres carrés) : orientation R_i et focale f_i de chaque image échantillon.
3. Verticale du monde : bords verticaux des panneaux publicitaires (détecteur LSD).
4. Repères du bassin : ligne d'eau du bord opposé, détectée par sa couleur (rouge 0-2 m,
   jaune 2-5/6 m, vert au milieu), suivie sur toutes les images -> positions X connues à Y = W.
5. Position de la caméra (C) et orientation absolue par moindres carrés.

Résultat : une caméra complète (K, R, t) pour chaque image de la vidéo (interpolée entre les
échantillons), plus un rapport de qualité. Les positions sont estimées, pas certifiées : le
rapport donne l'erreur angulaire résiduelle et la part d'images recalées.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot
from scipy.spatial.transform import Slerp

from .video import open_video
from .camera import Camera

WORK_W = 640                # largeur de travail pour le recalage


# ----------------------------------------------------------------------------- masques
def water_mask(bgr, hsv=None):
    if hsv is None:
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (70, 60, 60), (100, 255, 255))
    return cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))


def background_mask(bgr, wm=None):
    """Tout ce qui est au-dessus du plan d'eau (décor fixe). `wm` : masque d'eau déjà calculé (évite de le refaire)."""
    m = water_mask(bgr) if wm is None else wm
    h, _ = m.shape
    has = (m > 0).any(0)
    top = np.where(has, np.argmax(m > 0, axis=0), h)
    yy = np.arange(h)[:, None]
    return ((yy < top[None, :] - 3).astype(np.uint8)) * 255


# ----------------------------------------------------------------------------- recalage
class _Features:
    def __init__(self):
        self.orb = cv2.ORB_create(2500, fastThreshold=10)
        self.bf = cv2.BFMatcher(cv2.NORM_HAMMING)

    def compute(self, small):
        """Points (tableau N×2) et descripteurs : des tableaux numpy, transmissibles entre processus."""
        g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        kps, des = self.orb.detectAndCompute(g, background_mask(small))
        pts = np.float32([k.pt for k in kps]).reshape(-1, 2)
        return pts, des

    def match(self, fa, fb, rng, per_pair=40, min_inliers=25):
        ka, da = fa
        kb, db = fb
        if da is None or db is None or len(ka) < 20 or len(kb) < 20:
            return None
        ms = self.bf.knnMatch(da, db, k=2)
        good = [m for m, n in (p for p in ms if len(p) == 2) if m.distance < 0.8 * n.distance]
        if len(good) < 25:
            return None
        A = np.float32(ka[[m.queryIdx for m in good]])
        B = np.float32(kb[[m.trainIdx for m in good]])
        H, inl = cv2.findHomography(A, B, cv2.RANSAC, 2.0)
        if H is None or inl.sum() < min_inliers:
            return None
        idx = np.flatnonzero(inl.ravel())
        idx = rng.choice(idx, min(per_pair, len(idx)), replace=False)
        return A[idx], B[idx]


def _rotation_from_matches(pa, pb, K):
    """Rotation entre deux images (caméra qui pivote sur place) déduite de l'homographie des points appariés.
    None si l'homographie est dégénérée (points alignés ou confondus) : l'image garde alors la rotation de la
    précédente, et l'ajustement global corrige ensuite."""
    H, _ = cv2.findHomography(np.asarray(pa, np.float32), np.asarray(pb, np.float32), 0)
    if H is None or not np.all(np.isfinite(H)):
        return None
    U, _, Vt = np.linalg.svd(np.linalg.inv(K) @ H @ K)
    Rr = U @ Vt
    if np.linalg.det(Rr) < 0:
        Rr = -Rr
    return Rr


def _skew(v):
    """Matrices antisymétriques [v]x (m, 3, 3) de vecteurs (m, 3)."""
    S = np.zeros(v.shape[:-1] + (3, 3))
    S[..., 0, 1], S[..., 0, 2], S[..., 1, 2] = -v[..., 2], v[..., 1], -v[..., 0]
    S[..., 1, 0], S[..., 2, 0], S[..., 2, 1] = v[..., 2], -v[..., 1], v[..., 0]
    return S


def _rotvec_derivatives(V, R):
    """dR/dv_k (m, 3, 3, 3) des matrices R = exp([v]x) (m, 3, 3) — formule de Gallego et Yezzi (2015) :
    dR/dv_k = (v_k [v]x + [v x (I - R) e_k]x) R / |v|², et [e_k]x quand v ≈ 0."""
    V = np.asarray(V, float)
    th2 = (V ** 2).sum(1)
    E = np.eye(3)
    out = np.empty((len(V), 3, 3, 3))
    Sv = _skew(V)
    small = th2 < 1e-16
    for k in range(3):
        w = np.cross(V, (E[None] - R)[:, :, k])
        num = V[:, k, None, None] * Sv + _skew(w)
        d = num @ R / np.where(small, 1.0, th2)[:, None, None]
        d[small] = _skew(E[k])[None]
        out[:, k] = d
    return out


def _reprojection_jacobian(x, n, I, J, PA, c, extra_rows):
    """Jacobienne ANALYTIQUE (creuse) des résidus de reprojection de ``_bundle`` / ``_bundle_refine`` (P2-708).

    Remplace les différences finies groupées de scipy (~la moitié du temps d'ajustement). Paramètres par image :
    vecteur-rotation (3) puis log de la focale. ``extra_rows`` : [(ligne, colonne, valeur)] des résidus de contrainte
    (linéaires) ajoutés après les 2·N résidus de reprojection."""
    from scipy.sparse import csr_matrix
    X = x.reshape(n, 4)
    Rs = _rotvec_matrices(X[:, :3])
    fs = np.exp(X[:, 3])
    dR = _rotvec_derivatives(X[:, :3], Rs)
    N = len(PA)
    fI = fs[I][:, None]
    fJ = fs[J][:, None]
    u = (PA - c) / fI
    da = np.column_stack([u, np.ones(N)])
    RI, RJ = Rs[I], Rs[J]
    d = np.einsum('nji,nj->ni', RI, da)                  # R_I^T da
    q = np.einsum('nij,nj->ni', RJ, d)                   # R_J d
    iz = 1.0 / q[:, 2]
    # dp/dq (N, 2, 3)
    A = np.zeros((N, 2, 3))
    A[:, 0, 0] = A[:, 1, 1] = fJ[:, 0] * iz
    A[:, 0, 2] = -fJ[:, 0] * q[:, 0] * iz ** 2
    A[:, 1, 2] = -fJ[:, 0] * q[:, 1] * iz ** 2
    cols = np.empty((N, 8), int)
    vals = np.empty((N, 2, 8))
    for k in range(3):
        dd = np.einsum('nji,nj->ni', dR[I, k], da)
        vals[:, :, k] = np.einsum('nab,nb->na', A, np.einsum('nij,nj->ni', RJ, dd))
        vals[:, :, 4 + k] = np.einsum('nab,nb->na', A, np.einsum('nij,nj->ni', dR[J, k], d))
        cols[:, k], cols[:, 4 + k] = 4 * I + k, 4 * J + k
    dda = np.column_stack([-u, np.zeros(N)])
    vals[:, :, 3] = np.einsum('nab,nb->na', A, np.einsum('nij,nj->ni', RJ, np.einsum('nji,nj->ni', RI, dda)))
    vals[:, :, 7] = fJ * q[:, :2] * iz[:, None]
    cols[:, 3], cols[:, 7] = 4 * I + 3, 4 * J + 3
    rows = np.repeat(np.arange(2 * N).reshape(N, 2)[:, :, None], 8, axis=2)
    r = [rows.ravel()]; cl = [np.broadcast_to(cols[:, None, :], (N, 2, 8)).ravel()]; v = [vals.ravel()]
    if extra_rows:
        e = np.asarray(extra_rows, float)
        r.append(2 * N + e[:, 0].astype(int)); cl.append(e[:, 1].astype(int)); v.append(e[:, 2])
    m = 2 * N + (int(max(e[0] for e in extra_rows)) + 1 if extra_rows else 0)
    return csr_matrix((np.concatenate(v), (np.concatenate(r), np.concatenate(cl))), shape=(m, 4 * n))


# P2-709 : l'ajustement INITIAL (premier bloc, départs focale ×0,8 et ×1,25) s'arrêtait toujours à ``max_nfev`` (150)
# avec la tolérance par défaut (1e-8) : la fin n'améliorait le coût que de ~0,01 % (957,7 -> 957,3), alors que
# l'ajustement global ``_bundle_refine`` qui suit repart de cette solution et converge seul (~23 itérations).
# Arrêt dès que le coût baisse de moins de 1e-5 en relatif : 150 -> ~40–70 évaluations, ~3 s de moins par plage de
# 30 s, précision bassin mesurée sur vérité terrain inchangée aux variations d'échantillonnage près (journal, P2-709).
BUNDLE_INIT_FTOL = 1e-5


def _bundle(n, obs, size, f0, anchors=None, max_nfev=200, ftol=1e-8):
    """obs : [(i, j, pts_i, pts_j)] ; anchors : {i: (R, f)} valeurs imposées (raccord des blocs).

    ``ftol`` : tolérance relative d'arrêt sur le coût (même sens que dans ``least_squares``), voir ``BUNDLE_INIT_FTOL``."""
    w, h = size
    c = np.array([w / 2, h / 2])
    K = np.array([[f0, 0, c[0]], [0, f0, c[1]], [0, 0, 1.0]])
    Kinv = np.linalg.inv(K)
    R = [anchors[0][0] if anchors and 0 in anchors else np.eye(3)]
    cons = {o[0]: o for o in obs if o[1] == o[0] + 1}
    for i in range(n - 1):
        Rr = _rotation_from_matches(cons[i][2], cons[i][3], K) if i in cons else None
        R.append(Rr @ R[-1] if Rr is not None else R[-1])
    x0 = np.concatenate([np.r_[Rot.from_matrix(r).as_rotvec(), np.log(f0)] for r in R])
    if anchors:
        for i, (Ra, fa) in anchors.items():
            x0[4 * i:4 * i + 4] = np.r_[Rot.from_matrix(Ra).as_rotvec(), np.log(fa)]
    I = np.concatenate([[o[0]] * len(o[2]) for o in obs])
    J = np.concatenate([[o[1]] * len(o[2]) for o in obs])
    PA = np.concatenate([o[2] for o in obs])
    PB = np.concatenate([o[3] for o in obs])
    anc_idx = sorted(anchors) if anchors else [0]
    anc_val = np.concatenate([x0[4 * i:4 * i + 3] for i in anc_idx])

    def unpack(x):
        x = x.reshape(n, 4)
        return Rot.from_rotvec(x[:, :3]).as_matrix(), np.exp(x[:, 3])

    def res(x):
        Rs, fs = unpack(x)
        da = np.column_stack([(PA - c) / fs[I, None], np.ones(len(PA))])
        d = np.einsum('nji,nj->ni', Rs[I], da)
        q = np.einsum('nij,nj->ni', Rs[J], d)
        p = fs[J, None] * q[:, :2] / q[:, 2:3] + c
        anc = np.concatenate([x[4 * i:4 * i + 3] for i in anc_idx]) - anc_val
        return np.concatenate([(p - PB).ravel(), 200 * anc])

    # P2-708 : jacobienne analytique (avant : différences finies groupées sur ``jac_sparsity``)
    extra = [(3 * q + k, 4 * i + k, 200.0) for q, i in enumerate(anc_idx) for k in range(3)]

    def jac(x):
        return _reprojection_jacobian(x, n, I, J, PA, c, extra)

    lb = np.full(n * 4, -np.inf); ub = np.full(n * 4, np.inf)
    lb[3::4] = np.log(0.3 * w); ub[3::4] = np.log(8 * w)
    x0[3::4] = np.clip(x0[3::4], lb[3::4] + 1e-3, ub[3::4] - 1e-3)
    # P2-711 : pas résolus exactement (équations normales) au lieu de ``least_squares`` trf + lsmr
    xs, _ = _robust_lm(res, jac, x0, lb, ub, 1.5, max_nfev, ftol)
    Rs, fs = unpack(xs)
    err = np.linalg.norm(res(xs)[:len(PA) * 2].reshape(-1, 2), axis=1)
    return Rs, fs, err


def _robust_lm(res, jac, x0, lb, ub, f_scale=1.5, max_nfev=200, ftol=1e-8, xtol=1e-8):
    """Levenberg-Marquardt robuste (perte « soft_l1 ») pour les ajustements de la calibration (P2-711).

    ``least_squares`` (trf) résout chaque pas par ``lsmr`` (méthode itérative : ~230 produits matrice-vecteur par
    pas) alors qu'il n'y a que 4 paramètres par image (~300) : ici le pas est résolu EXACTEMENT sur les équations
    normales JᵀWJ (petite matrice dense, résolution directe), pondérées comme la perte soft_l1 (W = ρ'(z), z = (r/f_scale)²).
    Bornes : paramètres actifs fixés, pas projeté sur [lb, ub]. Arrêt comme ``least_squares`` (``ftol`` relatif sur
    le coût, ``xtol`` sur le pas). Renvoie (x, nfev)."""
    x = np.clip(np.asarray(x0, float), lb, ub)
    s2 = f_scale ** 2

    def cost_of(r):
        z = (r / f_scale) ** 2
        return s2 * np.sum(np.sqrt(1.0 + z) - 1.0), 1.0 / np.sqrt(1.0 + z)

    r = res(x); nfev = 1
    cost, wgt = cost_of(r)
    lam = 1e-3
    while nfev < max_nfev:
        Jm = jac(x)
        Jw = Jm.multiply(wgt[:, None]).tocsr() if hasattr(Jm, "multiply") else Jm * wgt[:, None]
        A = np.asarray((Jm.T @ Jw).todense() if hasattr(Jw, "todense") else Jm.T @ Jw)
        g = np.asarray(Jw.T @ r).ravel()
        D = np.maximum(np.diag(A), 1e-12)
        # paramètres bloqués sur une borne que la descente pousserait à franchir : fixés pour ce pas
        free = ~(((x <= lb) & (g > 0)) | ((x >= ub) & (g < 0)))
        Af, gf, Df = A[np.ix_(free, free)], g[free], D[free]
        improved = False
        while nfev < max_nfev:
            step = np.zeros_like(x)
            try:
                step[free] = -np.linalg.solve(Af + np.diag(lam * Df), gf)
            except np.linalg.LinAlgError:
                lam *= 4.0
                if lam > 1e12:
                    break
                continue
            xn = np.clip(x + step, lb, ub)
            rn = res(xn); nfev += 1
            cn, wn = cost_of(rn)
            if np.isfinite(cn) and cn < cost:
                dx = np.abs(xn - x).max(); dF = cost - cn
                x, r, wgt = xn, rn, wn
                prev, cost = cost, cn
                lam = max(lam / 3.0, 1e-12)
                improved = True
                break
            lam *= 4.0
            if lam > 1e12:
                break
        if not improved:
            break
        if dF <= ftol * prev or dx <= xtol * (xtol + np.abs(x).max()):
            break
    return x, nfev


# ----------------------------------------------------------------------------- repères
def _rays(uv, R, f, c):
    uv = np.atleast_2d(np.asarray(uv, float))
    d = np.column_stack([(uv - c) / f, np.ones(len(uv))]) @ R
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def _vertical_segments(bgr, min_len, bg=None):
    """Segments presque verticaux du décor (au-dessus de l'eau). P2-710 : le détecteur ne parcourt que les lignes
    d'image qui contiennent du décor (+ une marge de 16 px) : l'eau, en bas de l'image, ne peut rien apporter (milieu du
    segment exigé dans le décor) et coûtait jusqu'aux 2/3 du temps de détection."""
    m = background_mask(bgr) if bg is None else bg
    rows = np.flatnonzero(m.any(1))
    out = []
    if len(rows) == 0:
        return out
    y_end = min(bgr.shape[0], int(rows[-1]) + 1 + 16)
    g = cv2.cvtColor(bgr[:y_end], cv2.COLOR_BGR2GRAY)
    L = cv2.createLineSegmentDetector().detect(g)[0]
    if L is None:
        return out
    for x1, y1, x2, y2 in L.reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1
        if np.hypot(dx, dy) >= min_len and abs(dx) < 0.3 * abs(dy) and m[int((y1 + y2) / 2), int((x1 + x2) / 2)]:
            out.append(((x1, y1), (x2, y2)))
    return out


def _rope_pixels(bgr, hsv=None, wm=None):
    """Ligne d'eau du bord opposé : premier pixel rouge/jaune saturé en remontant depuis le haut
    du plan d'eau (la goulotte entre l'eau et la ligne n'est pas « eau » pour le masque).

    P2-710 : même parcours (de y0 + 2 jusqu'à y0 - up, premier pixel qui convient) calculé pour toutes les colonnes
    d'un coup au lieu d'une boucle Python par pixel ; `hsv` / `wm` déjà calculés sont réutilisés."""
    if hsv is None:
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    if wm is None:
        wm = water_mask(bgr, hsv)
    h, w = wm.shape
    has = (wm > 0).any(0)
    top = np.argmax(wm > 0, axis=0)
    step = max(1, w // 640)
    up = max(8, h // 24)
    xs = np.arange(0, w, step)
    xs = xs[has[xs]]
    if len(xs) == 0:
        return []
    y0 = top[xs].astype(np.int64)
    start = np.minimum(h - 1, y0 + 2)
    stop = np.maximum(0, y0 - up)                     # dernière ligne examinée (incluse)
    ys = start[:, None] - np.arange(up + 3)[None, :]  # up + 3 = longueur maximale du parcours
    valid = ys >= stop[:, None]
    px = hsv[np.clip(ys, 0, h - 1), xs[:, None]].astype(np.int16)
    H, S, V = px[..., 0], px[..., 1], px[..., 2]
    sat = (S >= 90) & (V >= 70)
    red = sat & ((H <= 8) | (H >= 170))
    yellow = sat & (H >= 18) & (H <= 35)
    hit = valid & (red | yellow)
    first = np.argmax(hit, axis=1)
    out = []
    for c in np.flatnonzero(hit.any(1)):
        j = first[c]
        out.append((int(xs[c]), int(ys[c, j]), 'red' if red[c, j] else 'yellow'))
    return out


def _near_edge_pixels(bgr, wm=None):
    """Bord PROCHE du plan d'eau (côté caméra, y = 0) : dernier pixel d'eau de chaque colonne, seulement quand du
    non-eau le suit sur une bande franche et que ce n'est pas le bas de l'image (bord proche hors champ : rien).

    P2-309 : la ligne d'eau du bord opposé est une droite ; la pose ne la contraint pas en rotation autour d'elle-même
    (tangage), laissée à la verticale du décor (~0,4° d'erreur avec zoom -> côté caméra ~0,4 m). Le bord proche,
    droite parallèle connue (y = 0, z = 0), fixe ce tangage quand il est visible."""
    wm = (water_mask(bgr) if wm is None else wm) > 0
    h, w = wm.shape
    step = max(1, w // 640)
    band = max(6, h // 48)
    margin = max(4, h // 60)
    out = []
    for x in range(0, w, step):
        col = wm[:, x]
        if not col.any():
            continue
        yb = h - 1 - int(np.argmax(col[::-1]))
        if yb >= h - margin or yb + 1 + band > h:
            continue
        if col[yb + 1:yb + 1 + band].any() or col[max(0, yb - band):yb].mean() < 0.9:
            continue
        out.append((x, yb + 0.5))
    return out


def _ransac_plane_normal(vecs, thr, rng, iters=3000):
    best = None
    for _ in range(iters):
        i, j = rng.choice(len(vecs), 2, replace=False)
        n = np.cross(vecs[i], vecs[j])
        if np.linalg.norm(n) < 1e-6:
            continue
        n /= np.linalg.norm(n)
        inl = np.abs(vecs @ n) < thr
        if best is None or inl.sum() > best[1].sum():
            best = (n, inl)
    n, inl = best
    _, _, Vt = np.linalg.svd(vecs[inl], full_matrices=False)
    return Vt[-1], inl


def _vertical_up(normals, lengths, thr, rng, iters=3000):
    """Verticale du monde depuis les normales des segments verticaux, pondérées par le CARRÉ de leur longueur.

    P1-343 (banc P2-305) : sur un décor chargé, des milliers de segments courts et un peu obliques (coins de motifs
    fusionnés par le détecteur) sont compatibles avec une verticale penchée de ~0,2–0,35° : le RANSAC par comptage
    (``_ransac_plane_normal``) la préférait à la vraie (plus de « verticaux » à tous les seuils). Or, la ligne d'eau
    étant une droite, la pose de la caméra s'appuie sur cette verticale : 0,3° de roulis devenaient ~0,7 m en x.
    Un long segment est à la fois plus précis et presque jamais fortuit : score et ajustement pondérés par
    longueur² (score MSAC tronqué au seuil), puis ajustement resserré à seuil/2. Mesuré : ~0,1° au lieu de 0,19–0,35°.
    ``lengths`` : longueur ANGULAIRE (px / focale de l'image), pour qu'une image zoomée ne pèse pas plus (P2-306)."""
    w = np.asarray(lengths, float) ** 2
    p = w / w.sum()
    best = None
    for _ in range(iters):
        i, j = rng.choice(len(normals), 2, replace=False, p=p)
        n = np.cross(normals[i], normals[j])
        nn = np.linalg.norm(n)
        if nn < 1e-6:
            continue
        n /= nn
        score = (w * np.clip(1 - (np.abs(normals @ n) / thr) ** 2, 0, None)).sum()
        if best is None or score > best[0]:
            best = (score, n)
    n = best[1]
    for t in (thr, thr / 2):
        inl = np.abs(normals @ n) < t
        _, _, Vt = np.linalg.svd(normals[inl] * np.sqrt(w[inl])[:, None], full_matrices=False)
        n = Vt[-1]
    return n, np.abs(normals @ n) < thr


def _world_pose(up, rays, P, up_weight=1.0):
    def M_of(rv):
        return Rot.from_rotvec(rv).as_matrix()

    def res(p):
        M = M_of(p[:3]); C = p[3:]
        d = (P - C) @ M.T
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        return np.concatenate([(d - rays).ravel(), up_weight * (M[:, 2] - up)])

    z = up / np.linalg.norm(up)
    best = None
    for yaw in np.linspace(-np.pi, np.pi, 12, endpoint=False):
        hh = np.array([1.0, 0, 0]); hh -= z * (hh @ z); hh /= np.linalg.norm(hh)
        g = np.cross(z, hh)
        x = np.cos(yaw) * hh + np.sin(yaw) * g
        M0 = np.column_stack([x, np.cross(z, x), z])
        for C0 in ([P[:, 0].mean(), -10, 6], [P[:, 0].mean(), -5, 3], [P[:, 0].mean(), -20, 10]):
            s = least_squares(res, np.r_[Rot.from_matrix(M0).as_rotvec(), C0])
            if best is None or s.cost < best.cost:
                best = s
    M = M_of(best.x[:3]); C = best.x[3:]
    err = np.degrees(np.linalg.norm(res(best.x)[:-3].reshape(-1, 3), axis=1))
    return M, C, err


# ----------------------------------------------------------------------------- résultat
@dataclass
class CameraTrack:
    times: np.ndarray            # s (temps vidéo absolu) des échantillons
    rotvecs: np.ndarray          # (n,3) rotation monde -> caméra
    focals: np.ndarray           # (n,) px à la résolution vidéo
    center: np.ndarray           # (3,) position caméra (m)
    image_size: tuple
    quality: dict = field(default_factory=dict)

    def camera_at(self, t: float) -> Camera:
        t = float(np.clip(t, self.times[0], self.times[-1]))
        if not hasattr(self, "_slerp"):
            self._slerp = Slerp(self.times, Rot.from_rotvec(self.rotvecs))
        R = self._slerp([t]).as_matrix()[0]
        f = float(np.exp(np.interp(t, self.times, np.log(self.focals))))
        w, h = self.image_size
        K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
        return Camera(K, R, -R @ self.center, tuple(self.image_size), self.quality.get("erreur_deg", float("nan")))

    def to_dict(self):
        return {"times": self.times.tolist(), "rotvecs": self.rotvecs.tolist(), "focals": self.focals.tolist(),
                "center": self.center.tolist(), "image_size": list(self.image_size), "quality": self.quality}

    @staticmethod
    def from_dict(d):
        return CameraTrack(np.array(d["times"], float), np.array(d["rotvecs"], float), np.array(d["focals"], float),
                           np.array(d["center"], float), tuple(d["image_size"]), d.get("quality", {}))


class AutoCalibError(RuntimeError):
    def __init__(self, msg, partial=None):
        super().__init__(msg)
        self.partial = partial      # orientations relatives déjà calculées (raccord à une fenêtre voisine)


def _bundle_x0(Rs, fs):
    return np.concatenate([np.r_[Rot.from_matrix(r).as_rotvec(), np.log(f)] for r, f in zip(Rs, fs)])


def _bundle_refine(n, obs, size, Rs, fs, max_nfev=60, zoom_w=30.0):
    """Ajustement global depuis une solution initiale (rotation de l'image 0 fixée)."""
    w, h = size
    c = np.array([w / 2, h / 2])
    x0 = _bundle_x0(Rs, fs)
    I = np.concatenate([[o[0]] * len(o[2]) for o in obs])
    J = np.concatenate([[o[1]] * len(o[2]) for o in obs])
    PA = np.concatenate([o[2] for o in obs])
    PB = np.concatenate([o[3] for o in obs])
    a0 = x0[:3].copy()

    def unpack(x):
        x = x.reshape(n, 4)
        return Rot.from_rotvec(x[:, :3]).as_matrix(), np.exp(x[:, 3])

    def res(x):
        R_, f_ = unpack(x)
        da = np.column_stack([(PA - c) / f_[I, None], np.ones(len(PA))])
        d = np.einsum('nji,nj->ni', R_[I], da)
        q = np.einsum('nij,nj->ni', R_[J], d)
        p = f_[J, None] * q[:, :2] / q[:, 2:3] + c
        lf = x[3::4]
        # le zoom varie progressivement : continuité entre échantillons successifs
        return np.concatenate([(p - PB).ravel(), 200 * (x[:3] - a0), zoom_w * np.diff(lf)])

    # P2-708 : jacobienne analytique (avant : différences finies groupées sur ``jac_sparsity``)
    extra = [(k, k, 200.0) for k in range(3)]
    for i in range(n - 1):
        extra += [(3 + i, 4 * i + 3, -zoom_w), (3 + i, 4 * (i + 1) + 3, zoom_w)]

    def jac(x):
        return _reprojection_jacobian(x, n, I, J, PA, c, extra)

    lb = np.full(n * 4, -np.inf); ub = np.full(n * 4, np.inf)
    lb[3::4] = np.log(0.3 * w); ub[3::4] = np.log(8 * w)
    x0[3::4] = np.clip(x0[3::4], lb[3::4] + 1e-3, ub[3::4] - 1e-3)
    # P2-711 : pas résolus exactement (équations normales) au lieu de ``least_squares`` trf + lsmr
    xs, _ = _robust_lm(res, jac, x0, lb, ub, 1.5, max_nfev)
    R_, f_ = unpack(xs)
    err = np.linalg.norm(res(xs)[:len(PA) * 2].reshape(-1, 2), axis=1)
    return R_, f_, err


def _dense_run(v, bin_deg=0.25):
    """Étendue du plus gros bloc continu (histogramme) : robuste aux pixels isolés."""
    h, ed = np.histogram(v, bins=np.arange(v.min() - 1, v.max() + 1 + bin_deg, bin_deg))
    ok = h >= max(2, 0.15 * h.max())
    best, s = (0, 0.0, 0.0), None
    for i, o in enumerate(list(ok) + [False]):
        if o and s is None:
            s = i
        if not o and s is not None:
            m = h[s:i].sum()
            if m > best[0]:
                best = (m, ed[s], ed[i])
            s = None
    # Bornes au pixel près (pas au bord de case de 0,25°) : sur le banc P2-305, l'arrondi aux cases décalait les
    # extrémités rouge / jaune de ~0,15° et, la ligne d'eau étant une droite, la caméra de ~1° et ~0,8 m.
    inside = v[(v >= best[1]) & (v <= best[2])]
    if len(inside):
        return float(inside.min()), float(inside.max()), best[0]
    return best[1], best[2], best[0]


def _near_plane_normal(M, C):
    """Normale (repère caméra de référence) du plan passant par C et le bord proche (droite y = 0, z = 0)."""
    n = np.cross([1.0, 0.0, 0.0], -np.asarray(C, float))
    return M @ (n / max(np.linalg.norm(n), 1e-9))


def _rotvec_matrices(V):
    """Matrices de rotation (m, 3, 3) de vecteurs-rotation (m, 3) — formule de Rodrigues, vectorisée (P2-699).

    Identique à ``Rot.from_rotvec(v).as_matrix()`` aux arrondis près (~1e-16), sans le coût d'objet de scipy appelé
    ~290 000 fois par calibration automatique."""
    V = np.asarray(V, float)
    th = np.linalg.norm(V, axis=1)
    small = th < 1e-8
    ths = np.where(small, 1.0, th)
    a = np.where(small, 1.0, np.sin(th) / ths)          # sin(t)/t
    b = np.where(small, 0.5, (1.0 - np.cos(th)) / ths ** 2)   # (1-cos t)/t²
    Kx = np.zeros((len(V), 3, 3))
    x, y, z = V[:, 0], V[:, 1], V[:, 2]
    Kx[:, 0, 1], Kx[:, 0, 2], Kx[:, 1, 0] = -z, y, z
    Kx[:, 1, 2], Kx[:, 2, 0], Kx[:, 2, 1] = -x, -y, x
    return np.eye(3)[None] + a[:, None, None] * Kx + b[:, None, None] * (Kx @ Kx)


def _rope_residuals(X, rays, P, up, w_up, near, w_near):
    """Résidus de ``_pose_from_rope`` pour m jeux de paramètres (m, 6) à la fois -> (m, nres)."""
    # P2-713 : produits groupés par ``matmul`` (BLAS) au lieu d'``einsum`` non optimisé — mêmes résidus aux
    # arrondis près (~1e-16), ~2× moins de temps dans la recherche de pose.
    M = _rotvec_matrices(X[:, :3]); C = X[:, 3:]
    d = (P[None] - C[:, None]) @ M.transpose(0, 2, 1)
    d = d / np.sqrt((d * d).sum(axis=2, keepdims=True))
    r = [(d - rays[None]).reshape(len(X), -1), w_up * (M[:, :, 2] - up[None])]
    if near is not None:
        n = np.zeros((len(X), 3))
        n[:, 1], n[:, 2] = C[:, 2], -C[:, 1]
        n = n / np.maximum(np.sqrt((n * n).sum(axis=1, keepdims=True)), 1e-9)
        r.append(w_near * ((M @ n[:, :, None])[:, :, 0] @ near.T))
    return np.concatenate(r, axis=1)


# P2-702 : nombre de minima du Levenberg-Marquardt groupé repris par ``least_squares`` (le meilleur suffit en
# pratique ; les suivants couvrent une caméra sous l'eau rejetée ou deux minima de coût très proche).
POSE_POLISH_CANDIDATES = 6
# P2-714 : distance caméra -> bassin au-delà de laquelle un départ de la recherche de pose est abandonné.
POSE_MAX_CAMERA_DIST_M = 1000.0


def _batched_lm(X0, fun, max_iter=200, tol=1e-12, out_of_range=None):
    """Levenberg-Marquardt pour m départs à la fois : ``fun`` (m, p) -> résidus (m, n). Jacobienne par différences
    finies au même pas que le « 2-point » de scipy, calculée en un appel groupé. Renvoie (X, coût = ½‖r‖²).

    ``out_of_range`` (P2-714) : fonction (k, p) -> booléens ; un départ dont l'itéré sort du domaine physique est
    abandonné (coût infini, jamais retenu) au lieu de dériver jusqu'à ``max_iter``."""
    X = np.array(X0, float)
    m, p = X.shape
    eps_h = np.finfo(float).eps ** 0.5
    F = fun(X)
    cost = 0.5 * np.einsum('mn,mn->m', F, F)
    lam = np.full(m, 1e-3)
    active = np.isfinite(cost)
    eye = np.eye(p)
    for _ in range(max_iter):
        idx = np.flatnonzero(active)
        if not len(idx):
            break
        Xa, Fa = X[idx], F[idx]
        h = eps_h * np.where(Xa >= 0, 1.0, -1.0) * np.maximum(1.0, np.abs(Xa))
        Xp = (Xa[:, None, :] + h[:, :, None] * eye[None]).reshape(-1, p)
        dx = ((Xa[:, None, :] + h[:, :, None] * eye[None]) - Xa[:, None, :])[:, range(p), range(p)]
        J = (fun(Xp).reshape(len(idx), p, -1) - Fa[:, None, :]) / dx[:, :, None]   # (k, p, n) = Jᵀ
        A = J @ J.transpose(0, 2, 1)
        g = (J @ Fa[:, :, None])[:, :, 0]
        D = np.maximum(A[:, range(p), range(p)], 1e-12)
        with np.errstate(all="ignore"):
            step = -np.linalg.solve(A + (lam[idx, None] * D)[:, :, None] * eye[None], g[:, :, None])[:, :, 0]
            Xn = Xa + step
            Fn = fun(Xn)
            cn = 0.5 * (Fn * Fn).sum(axis=1)
        ok = np.isfinite(cn) & (cn < cost[idx])
        gain = np.where(ok, cost[idx] - cn, 0.0)
        good = idx[ok]
        X[good], F[good] = Xn[ok], Fn[ok]
        lam[good] = np.maximum(lam[good] / 3.0, 1e-12)
        lam[idx[~ok]] *= 4.0
        conv = (ok & (gain <= tol * np.maximum(cost[idx], 1e-30))) | (lam[idx] > 1e12) \
            | (np.abs(step).max(1) <= tol * (1.0 + np.abs(Xa).max(1)))
        cost[good] = cn[ok]
        active[idx[conv]] = False
        if out_of_range is not None and len(good):
            gone = good[out_of_range(X[good])]
            cost[gone] = np.inf
            active[gone] = False
    return X, cost


# P2-715 : deux minima du LM groupé sont la même pose si leurs rotations diffèrent de moins de 0,5° et leurs centres de
# moins de 5 cm (la plupart des bons départs convergent vers le même minimum).
POSE_SAME_MIN_DEG = 0.5
POSE_SAME_MIN_M = 0.05


def _distinct_minima(X, order, n):
    """Les ``n`` premiers indices de ``order`` (triés par coût) qui sont des poses distinctes : la reprise par
    ``least_squares`` couvre ainsi ``n`` minima différents au lieu de ``n`` copies du meilleur."""
    kept, mats = [], []
    for k in order:
        M = Rot.from_rotvec(X[k, :3]).as_matrix()
        same = False
        for j, Mj in zip(kept, mats):
            if np.linalg.norm(X[k, 3:] - X[j, 3:]) < POSE_SAME_MIN_M:
                c = np.clip((np.trace(M @ Mj.T) - 1.0) / 2.0, -1.0, 1.0)
                if np.degrees(np.arccos(c)) < POSE_SAME_MIN_DEG:
                    same = True
                    break
        if not same:
            kept.append(k); mats.append(M)
            if len(kept) >= n:
                break
    return kept


def _pose_from_rope(rays, P, up, w_up=3.0, near=None, w_near=1.0):
    """Rotation monde -> caméra de référence (M) et centre C : rayons de la ligne d'eau + verticale.

    ``near`` (P2-309) : rayons du bord proche (y = 0, z = 0) ; chacun doit être dans le plan (C, bord proche).

    P2-699 : résidus vectorisés et jacobienne par différences finies calculée en UN appel groupé (même pas que la
    jacobienne « 2-point » de scipy) : même ajustement, ~5× plus rapide (c'était le poste le plus lent du suivi)."""
    rays = np.asarray(rays, float); P = np.asarray(P, float); up = np.asarray(up, float)
    near = None if near is None else np.asarray(near, float)
    eps_h = np.finfo(float).eps ** 0.5

    def res(p):
        return _rope_residuals(p[None], rays, P, up, w_up, near, w_near)[0]

    def jac(p):
        h = eps_h * np.where(p >= 0, 1.0, -1.0) * np.maximum(1.0, np.abs(p))
        X = np.vstack([p, p + np.diag(h)])
        dx = (X[1:] - p).diagonal()
        F = _rope_residuals(X, rays, P, up, w_up, near, w_near)
        return ((F[1:] - F[0]) / dx[:, None]).T
    # P2-702 : les 120 départs sont ajustés ENSEMBLE (Levenberg-Marquardt groupé, un seul appel de résidus par
    # itération pour tous les départs) au lieu de 120 ``least_squares`` successifs ; seuls les meilleurs minima
    # sont ensuite repris par ``least_squares`` (mêmes critères d'arrêt qu'avant) -> même solution, ~10× plus vite.
    X0 = np.array([np.r_[rv, C0] for rv in Rot.random(60, random_state=1).as_rotvec()
                   for C0 in ([P[:, 0].mean(), -10, 6], [P[:, 0].mean(), -5, 4])])
    # P2-714 : ~15 % des départs partent vers une caméra « à l'infini » (centre à 10⁵–10⁹ m, coût bien au-dessus du
    # vrai minimum) et tournaient jusqu'à ``max_iter`` ; ils sont abandonnés dès que la caméra est à plus de
    # ``POSE_MAX_CAMERA_DIST_M`` du bassin (aucune caméra de match n'en est là).
    centre = P.mean(axis=0)
    X, cost = _batched_lm(X0, lambda X_: _rope_residuals(X_, rays, P, up, w_up, near, w_near),
                          out_of_range=lambda X_: np.linalg.norm(X_[:, 3:] - centre, axis=1) > POSE_MAX_CAMERA_DIST_M)
    best = None
    order = np.argsort(cost)
    above = [k for k in order if np.isfinite(cost[k]) and X[k, 5] > 0.5]     # caméra au-dessus de l'eau
    for k in _distinct_minima(X, above, POSE_POLISH_CANDIDATES):
        s = least_squares(res, X[k], jac=jac)
        if s.x[5] <= 0.5:
            continue
        if best is None or s.cost < best.cost:
            best = s
    if best is None:
        return None
    M = Rot.from_rotvec(best.x[:3]).as_matrix(); C = best.x[3:]
    d = (P - C) @ M.T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return M, C, np.degrees(np.arccos(np.clip((d * rays).sum(1), -1, 1)))


# P1-635 : longueurs de terrain essayées pour contrôler celle qui est réglée (longueurs usuelles parmi les 20–30 m
# réglables dans « Coder le match », ``analytics.pool.parse_pool_length``). Une longueur fausse (catégorie par défaut 30 m dans un bassin de 25 m) donne une caméra déplacée
# de plusieurs mètres et des distances, cartes et zones fausses, avec un écart de calibration qui reste petit.
LENGTH_CANDIDATES_M = (20.0, 25.0, 30.0)
# Mesuré sur le banc synthétique (bassin de 25 m) : 0,04° avec 25 m, 0,24° avec 30 m, 0,71° avec 20 m.
LENGTH_SUSPECT_MIN_GAIN_DEG = 0.08
LENGTH_SUSPECT_RATIO = 0.5


def _length_check(solve, best, length):
    """Compare l'ajustement de la ligne d'eau (sans bord proche, même base pour toutes) avec la longueur réglée et
    les longueurs usuelles. Renvoie {"longueur_controle": {...}} et, si une autre longueur s'ajuste nettement mieux,
    "longueur_suspecte_m" (jamais appliquée automatiquement : signalée à vérifier). {} si rien n'est mesurable."""
    if best is None:
        return {}
    err_cfg = float(best[3].mean())
    tried = {round(float(length), 1): round(err_cfg, 3)}
    for cand in LENGTH_CANDIDATES_M:
        if abs(cand - length) < 1.0:
            continue
        try:
            alt = solve(None, length=cand)
        except Exception:   # contrôle seulement : ne fait jamais échouer la calibration
            alt = None
        if alt is not None:
            tried[cand] = round(float(alt[3].mean()), 3)
    best_len = min(tried, key=tried.get)
    out = {"longueur_controle": {"reglee_m": round(float(length), 1), "erreur_deg_par_longueur": tried}}
    if (best_len != round(float(length), 1) and tried[best_len] <= LENGTH_SUSPECT_RATIO * err_cfg
            and err_cfg - tried[best_len] >= LENGTH_SUSPECT_MIN_GAIN_DEG):
        out["longueur_suspecte_m"] = best_len
    return out


REVISIT_MAX_DEG = 30.0     # au-delà, deux images clés ne voient pas la même partie du décor
REVISIT_ALL_KEYS = 20      # jusqu'à 20 images clés (40 s), toutes les paires sont testées
REVISIT_PER_KEY = 8        # au plus 8 revisites testées par image clé (les plus proches en direction)


def _revisit_candidates(K_idx, obs, size):
    """R30 : les revisites (images clés qui revoient le même décor) ne sont plus cherchées entre toutes les
    paires (O(n²), l'essentiel du temps de calibration) mais seulement entre images dont la direction de
    visée, estimée en enchaînant les images successives, est proche. La dérive sur 2 min reste de quelques
    degrés : les vraies revisites sont conservées."""
    f = float(size[0])                                   # focale grossière : seule l'ordre de grandeur compte
    Kp = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1.0]])
    cons = {o[0]: o for o in obs if o[1] == o[0] + 1}
    last = max(K_idx) if K_idx else 0
    R = [np.eye(3)]
    for i in range(last):
        o = cons.get(i)
        Rr = _rotation_from_matches(o[2], o[3], Kp) if o is not None else None
        R.append(Rr @ R[-1] if Rr is not None else R[-1])
    axes = np.array([R[i][2] for i in K_idx])           # direction de visée (repère de la 1re image)
    cand = set()
    for qi, a in enumerate(K_idx):
        later = list(range(qi + 2, len(K_idx)))
        if not later:
            continue
        ang = np.degrees(np.arccos(np.clip(axes[later] @ axes[qi], -1, 1)))
        order = np.argsort(ang)
        for j in order[:REVISIT_PER_KEY]:
            if ang[j] <= REVISIT_MAX_DEG:
                cand.add((a, K_idx[later[j]]))
    return cand


def auto_calibrate(video, start_s=0.0, end_s=None, length=25.0, width=20.0, step_s=0.4,
                   progress=None, log=lambda *a: None, per_pair=20, kf_every_s=2.0, block=120) -> CameraTrack:
    import time as _t
    t_start = _t.time()

    def prog(p, m):
        log(f"[{_t.time() - t_start:6.0f} s] {m}")
        if progress:
            progress(int(p), m)

    cap = open_video(video)
    if not cap.isOpened():
        raise AutoCalibError("Vidéo illisible.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    from .videoinfo import frame_count
    total = frame_count(cap, fps)
    if total is None:  # P2-201 : nombre d'images inconnu → lecture jusqu'à la fin réelle (ou end_s)
        total = int(end_s * fps) if end_s else 10 ** 9
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); Hh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    f0, f1 = int(start_s * fps), total if end_s is None else min(total, int(end_s * fps))
    stride = max(1, int(round(step_s * fps)))
    key_every = max(1, int(round(1.0 / step_s)))
    small_size = (WORK_W, int(round(Hh * WORK_W / W)))
    feats = _Features()
    rng = np.random.default_rng(0)
    F, times, keys = [], [], []
    cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
    n_expected = max(1, (f1 - f0) // stride)
    k = f0
    while k < f1:
        if not cap.grab():
            break
        if (k - f0) % stride == 0:
            ok, fr = cap.retrieve()
            if not ok:
                break
            idx = len(times)
            F.append(feats.compute(cv2.resize(fr, small_size, interpolation=cv2.INTER_AREA)))
            times.append(k / fps)
            if idx % key_every == 0:
                big = fr if W <= 1920 else cv2.resize(fr, (1920, int(Hh * 1920 / W)))
                sc = big.shape[1] / WORK_W
                hsv_b = cv2.cvtColor(big, cv2.COLOR_BGR2HSV)       # P2-710 : HSV et masques calculés une fois
                wm_b = water_mask(big, hsv_b)
                segs = [(np.array(a) / sc, np.array(b) / sc)
                        for a, b in _vertical_segments(big, 12 * big.shape[1] / 1280, background_mask(big, wm_b))]
                rope = [((x / sc, y / sc), lab) for x, y, lab in _rope_pixels(big, hsv_b, wm_b)]
                near_px = [(x / sc, y / sc) for x, y in _near_edge_pixels(big, wm_b)]
                keys.append((idx, segs, rope, near_px))
            if idx % 25 == 0:
                prog(1 + 9 * idx / n_expected, f"Calibration auto : lecture {idx}/{n_expected}")
        k += 1
    cap.release()
    n = len(times)
    if n < 20:
        raise AutoCalibError("Segment trop court pour la calibration automatique (20 s minimum).")

    # 1) recalage de proche en proche + estimation initiale
    obs, linked = [], 0
    for st in (1, 3):
        for i in range(n - st):
            m = feats.match(F[i], F[i + st], rng, per_pair)
            if m is not None:
                obs.append((i, i + st, m[0], m[1]))
                linked += st == 1
        prog(10 + 5 * st, "Calibration auto : mouvements de la caméra")
    if linked < 0.8 * (n - 1):
        raise AutoCalibError("Décor trop peu reconnu pour suivre les mouvements de la caméra.")
    # 2) boucles par l'apparence : images clés (une toutes les ~2 s) comparées toutes entre elles,
    #    sans dépendre de l'estimation (évite que la dérive empêche de retrouver les revisites)
    kf_step = max(1, int(round(kf_every_s / step_s)))
    K_idx = list(range(0, n, kf_step))
    # peu d'images clés (extrait court) : toutes les paires, coût négligeable et calibration plus juste
    cand = _revisit_candidates(K_idx, obs, small_size) if len(K_idx) > REVISIT_ALL_KEYS else None
    n_loop = 0
    for qi, a in enumerate(K_idx):
        for b in K_idx[qi + 2:]:
            if cand is not None and (a, b) not in cand:
                continue
            m = feats.match(F[a], F[b], rng, 15, min_inliers=40)
            if m is not None:
                obs.append((a, b, m[0], m[1])); n_loop += 1
        if qi % 10 == 0:
            prog(18 + 22 * qi / max(1, len(K_idx)), f"Calibration auto : revisites {qi}/{len(K_idx)}")
    # construction progressive : blocs successifs, réajustement global à chaque bloc
    seq = [o for o in obs if o[1] - o[0] <= 3]
    nb0 = min(n, block)
    best = None
    for fi in (0.8, 1.25):
        r = _bundle(nb0, [o for o in seq if o[1] < nb0], small_size, fi * WORK_W, None, max_nfev=150,
                    ftol=BUNDLE_INIT_FTOL)
        if best is None or np.median(r[2]) < np.median(best[2]):
            best = r
    Rs = list(best[0]); fs = list(best[1])
    cons = {o[0]: o for o in seq if o[1] == o[0] + 1}
    end = nb0
    while end < n:
        new_end = min(n, end + block)
        for i in range(end, new_end):          # prolongement par chaînage depuis la dernière image connue
            f_prev = fs[-1]
            Kp = np.array([[f_prev, 0, small_size[0] / 2], [0, f_prev, small_size[1] / 2], [0, 0, 1.0]])
            o = cons.get(i - 1)
            Rr = _rotation_from_matches(o[2], o[3], Kp) if o is not None else None
            Rs.append(Rr @ Rs[-1] if Rr is not None else Rs[-1])
            fs.append(f_prev)
        sub = [o for o in obs if o[1] < new_end]
        R_, f_, _ = _bundle_refine(new_end, sub, small_size, np.array(Rs), np.array(fs), max_nfev=60)
        Rs, fs = list(R_), list(f_)
        end = new_end
        prog(40 + 5 * end / n, f"Calibration auto : construction {end}/{n}")
    Rs, fs = np.array(Rs), np.array(fs)
    prog(45, "Calibration auto : ajustement global")
    # ajustement global avec les revisites, puis rejet des paires incohérentes (panneaux répétés)
    for it in range(4):
        Rs, fs, err_px = _bundle_refine(n, obs, small_size, Rs, fs, max_nfev=150 if it == 0 else 60)
        thr_bad = max(4.0, 4 * float(np.median(err_px)))
        pos, bad = 0, set()
        for q, o in enumerate(obs):
            m_ = len(o[2])
            if o[1] - o[0] > 3 and np.median(err_px[pos:pos + m_]) > thr_bad:
                bad.add(q)
            pos += m_
        log(f"ajustement {it}: écart médian {np.median(err_px):.2f} px, revisites rejetées {len(bad)}/{n_loop}")
        if not bad:
            break
        obs = [o for q, o in enumerate(obs) if q not in bad]
        prog(50 + 6 * it, "Calibration auto : ajustement global")

    partial = {"times": np.array(times), "Rs": Rs, "fs": fs, "W": W, "H": Hh,
               "keys": [(i, F[i]) for i in range(0, n, max(1, int(round(kf_every_s / step_s))))]}

    # 3) verticale (bords verticaux du décor)
    prog(66, "Calibration auto : verticale et ligne d'eau")
    c = np.array([small_size[0] / 2, small_size[1] / 2])
    normals, seg_len = [], []
    for idx, segs, _, _ in keys:
        for a, b in segs:
            r = _rays([a, b], Rs[idx], fs[idx], c)
            nv = np.cross(r[0], r[1]); nn = np.linalg.norm(nv)
            if nn > 1e-6:
                normals.append(nv / nn); seg_len.append(float(np.hypot(*(np.asarray(b) - np.asarray(a)))) / fs[idx])
    if len(normals) < 50:
        raise AutoCalibError("Pas assez de lignes verticales dans le décor pour trouver la verticale.", partial)
    up, inl_up = _vertical_up(np.array(normals), np.array(seg_len), 0.004, rng)
    if up[1] > 0:
        up = -up

    # 4) ligne d'eau du bord opposé : repères 0 / 2 / 5-6 m de chaque côté
    D, L = [], []
    for idx, _, rope, _ in keys:
        for (x, y), lab in rope:
            D.append(_rays([[x, y]], Rs[idx], fs[idx], c)[0]); L.append(lab)
    D = np.array(D); L = np.array(L)
    if len(D) < 100 or (L == 'red').sum() < 20 or (L == 'yellow').sum() < 20:
        raise AutoCalibError("Ligne d'eau du bord opposé (rouge/jaune) introuvable.", partial)
    nedge, _ = _ransac_plane_normal(D, 0.003, rng)
    onl = np.abs(D @ nedge) < 0.003
    e1 = D[onl].mean(0); e1 -= nedge * (e1 @ nedge); e1 /= np.linalg.norm(e1)
    e2 = np.cross(nedge, e1)
    phi = np.degrees(np.arctan2(D @ e2, D @ e1))
    red, yel = phi[onl & (L == 'red')], phi[onl & (L == 'yellow')]
    allp = np.sort(np.concatenate([red, yel]))
    g = int(np.argmax(np.diff(allp)))
    mid = 0.5 * (allp[g] + allp[g + 1])
    parts = {"rl": red[red < mid], "yl": yel[yel < mid], "yr": yel[yel > mid], "rr": red[red > mid]}
    log("ligne d'eau : " + ", ".join(f"{k}={len(v)}" for k, v in parts.items()))
    if min(len(v) for v in parts.values()) < 15:
        raise AutoCalibError("Les deux extrémités du bassin n'ont pas été vues : analyser un segment plus long.", partial)
    ext = {k: _dense_run(v) for k, v in parts.items()}
    ray = lambda a: np.cos(np.radians(a)) * e1 + np.sin(np.radians(a)) * e2
    # 5) bord proche (P2-309) : utilisé seulement s'il forme une droite nette, parallèle à la ligne d'eau, et étendue
    near = None
    Dn = np.array([_rays([p], Rs[idx], fs[idx], c)[0] for idx, _, _, near_px in keys for p in near_px]).reshape(-1, 3)
    if len(Dn) >= 100:
        nn_, _ = _ransac_plane_normal(Dn, 0.003, rng)
        on_n = np.abs(Dn @ nn_) < 0.003
        # deux droites parallèles (bord opposé, bord proche) : leurs plans contiennent tous deux leur direction
        dir_far = np.cross(nedge, nn_)
        span = 0.0
        if on_n.sum() >= 100 and np.linalg.norm(dir_far) > 1e-6:
            dir_far /= np.linalg.norm(dir_far)
            f1 = np.cross(nn_, dir_far)
            if Dn[on_n].mean(0) @ f1 < 0:
                f1 = -f1
            ang = np.degrees(np.arctan2(Dn[on_n] @ dir_far, Dn[on_n] @ f1))
            span = float(np.percentile(ang, 95) - np.percentile(ang, 5))
        if span >= 20.0 and on_n.mean() >= 0.5:
            sel = np.flatnonzero(on_n)
            near = Dn[sel[np.linspace(0, len(sel) - 1, min(60, len(sel))).astype(int)]]
        log(f"bord proche : {int(on_n.sum())}/{len(Dn)} pixels alignés, étendue {span:.0f}°"
            + ("" if near is not None else " -> non utilisé"))
    def _solve(near_rays, length=length):
        best = None
        for zone in (5.0, 6.0):
            o = [(ext["rl"][0], 0.0), (ext["rl"][1], 2.0), (ext["yl"][0], 2.0), (ext["yl"][1], zone),
                 (ext["yr"][0], length - zone), (ext["yr"][1], length - 2), (ext["rr"][0], length - 2),
                 (ext["rr"][1], length)]
            for sgn in (1, -1):
                P = np.array([[x if sgn > 0 else length - x, width, 0.0] for _, x in o])
                R_ = np.array([ray(a) for a, _ in o])
                # avec le bord proche, la verticale ne fixe plus seule le tangage : poids réduit (banc P2-306 :
                # 3,0 -> 1,0 ramène le côté caméra de 0,42 à 0,10 m avec zoom ×1,5)
                r = _pose_from_rope(R_, P, up, near=near_rays, w_up=3.0 if near_rays is None else 1.0)
                if r is None:
                    continue
                M, C, e = r
                if not (C[1] < width / 2 and 1.0 < C[2] < 40):     # caméra du côté proche (pas de miroir)
                    continue
                if best is None or e.mean() < best[3].mean():
                    best = (M, C, zone, e, R_, P)
        return best

    best = _solve(None)
    length_check = _length_check(_solve, best, length)
    near_used = False
    if near is not None and best is not None:
        with_near = _solve(near)
        if with_near is not None:
            near_res = np.degrees(np.abs(near @ _near_plane_normal(with_near[0], with_near[1])))
            # garde-fou : le bord proche doit être cohérent avec la ligne d'eau (droite parallèle à 20 m), sinon
            # (bandeau incrusté, objet au premier plan pris pour le bord) il est ignoré
            # (l'écart de la ligne d'eau seul ne départage pas : sur le banc avec zoom, la pose fausse de 0,4 m côté
            # caméra l'ajuste à 0,02°, la juste à 0,10° — les deux bien en dessous du seuil de 0,25° (~0,1 m à 25 m))
            e_plain = float(best[3].mean())
            if float(np.median(near_res)) < 0.12 and float(with_near[3].mean()) < max(0.25, 1.5 * e_plain):
                best, near_used = with_near, True
            log(f"bord proche : écart médian {float(np.median(near_res)):.3f}°, "
                f"ligne d'eau {with_near[3].mean():.3f}° (sans : {e_plain:.3f}°) -> "
                + ("utilisé" if near_used else "ignoré"))
    if best is None:
        raise AutoCalibError("Position de la caméra incohérente.", partial)
    M, C, zone, e, rope_rays, rope_pts = best
    rot = np.array([Rot.from_matrix(Rs[i] @ M).as_rotvec() for i in range(n)])
    dist = float(np.linalg.norm(C - [length / 2, width / 2, 0]))
    quality = {
        "erreur_deg": round(float(e.mean()), 2),
        "erreur_m_approx": round(float(np.radians(e.mean()) * dist), 2),
        "recalage_px_median": round(float(np.median(err_px)), 2),
        "images_recalees_pct": round(100 * linked / max(1, n - 1), 1),
        "lignes_verticales": int(inl_up.sum()),
        "camera_m": [round(float(v), 1) for v in C],
        "zone_jaune_m": zone,
        "bord_proche": "utilisé" if near_used else "non visible ou incohérent",
        "methode": "automatique (décor + ligne d'eau du bord opposé" + (" + bord proche)" if near_used else ")"),
    }
    if length_check:
        quality.update(length_check)
    log(json.dumps(quality, ensure_ascii=False))
    prog(70, f"Calibration auto terminée (écart ~{quality['erreur_m_approx']} m sur le bord opposé)")
    tr = CameraTrack(np.array(times), rot, fs * (W / WORK_W), C, (W, Hh), quality)
    tr._partial, tr._M = partial, M
    tr._rope = (rope_rays, rope_pts, up)
    return tr


def _refit_fixed_center(tr: "CameraTrack", C, log=lambda *a: None):
    """Caméra sur trépied : une fenêtre est recalculée avec le centre commun du match (rotation seule).
    Renvoie False si ce centre explique nettement moins bien la ligne d'eau de cette fenêtre."""
    rope = getattr(tr, "_rope", None)
    if rope is None:
        return False
    rays, P, up = rope
    C = np.asarray(C, float)

    def res(rv):
        M = Rot.from_rotvec(rv).as_matrix()
        d = (P - C) @ M.T
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        return np.concatenate([(d - rays).ravel(), 3.0 * (M[:, 2] - up)])

    sol = least_squares(res, Rot.from_matrix(tr._M).as_rotvec())
    M = Rot.from_rotvec(sol.x).as_matrix()
    d = (P - C) @ M.T
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    e = np.degrees(np.arccos(np.clip((d * rays).sum(1), -1, 1)))
    e0 = float(tr.quality.get("erreur_deg") or 0.0)
    if e.mean() > max(1.5 * e0, e0 + 0.7):
        return False
    Rs = tr._partial["Rs"]
    tr.rotvecs = np.array([Rot.from_matrix(Rs[i] @ M).as_rotvec() for i in range(len(Rs))])
    tr.center = C.copy()
    tr._M = M
    tr.__dict__.pop("_slerp", None)
    dist = float(np.linalg.norm(C - [12.5, 10.0, 0]))
    tr.quality.update({"erreur_deg": round(float(e.mean()), 2),
                       "erreur_m_approx": round(float(np.radians(e.mean()) * dist), 2),
                       "camera_m": [round(float(v), 1) for v in C], "centre": "commun au match"})
    return True


def _link_to(partial, ref: CameraTrack, feats=None, rng=None, max_pairs=40):
    """Raccorde une fenêtre sans repères suffisants à une fenêtre calibrée : recalage direct
    d'images clés des deux fenêtres sur le décor commun (même centre optique)."""
    feats = feats or _Features()
    rng = rng or np.random.default_rng(0)
    rp = ref._partial
    c = np.array([WORK_W / 2, partial["H"] * WORK_W / partial["W"] / 2])
    Ms = []
    for i, fi in partial["keys"]:
        for j, fj in rp["keys"]:
            m = feats.match(fi, fj, rng, 60, min_inliers=60)
            if m is None:
                continue
            H, _ = cv2.findHomography(m[0], m[1], cv2.RANSAC, 2.0)
            if H is None:
                continue
            Ki = np.array([[partial["fs"][i], 0, c[0]], [0, partial["fs"][i], c[1]], [0, 0, 1.0]])
            Kj = np.array([[rp["fs"][j], 0, c[0]], [0, rp["fs"][j], c[1]], [0, 0, 1.0]])
            U, _, Vt = np.linalg.svd(np.linalg.inv(Kj) @ H @ Ki)
            Rr = U @ Vt
            if np.linalg.det(Rr) < 0:
                Rr = -Rr
            Rw_j = rp["Rs"][j] @ ref._M
            Ms.append(partial["Rs"][i].T @ (Rr.T @ Rw_j))
            if len(Ms) >= max_pairs:
                break
        if len(Ms) >= max_pairs:
            break
    if len(Ms) < 3:
        return None
    M = Rot.from_matrix(np.array(Ms)).mean().as_matrix()
    spread = np.degrees(np.median([(Rot.from_matrix(x) * Rot.from_matrix(M).inv()).magnitude() for x in Ms]))
    n = len(partial["times"])
    rot = np.array([Rot.from_matrix(partial["Rs"][k] @ M).as_rotvec() for k in range(n)])
    q = dict(ref.quality)
    q.update({"methode": "raccord à une fenêtre voisine", "raccord_paires": len(Ms), "raccord_dispersion_deg": round(float(spread), 2)})
    tr = CameraTrack(partial["times"], rot, partial["fs"] * (partial["W"] / WORK_W), ref.center, (partial["W"], partial["H"]), q)
    tr._partial, tr._M = partial, M
    return tr


class PiecewiseTrack:
    """Suite de fenêtres calibrées indépendamment (≈ 2 min chacune) : le temps de calcul reste
    proportionnel à la durée et une dérive ne se propage pas d'une fenêtre à l'autre."""

    def __init__(self, pieces):
        self.pieces = sorted(pieces, key=lambda p: p.times[0])
        self.image_size = self.pieces[0].image_size
        self.center = np.median([p.center for p in self.pieces], axis=0)
        self.times = np.array([self.pieces[0].times[0], self.pieces[-1].times[-1]])
        def worst(key):
            vals = [float(p.quality[key]) for p in self.pieces if p.quality.get(key) is not None]
            return round(max(vals), 2) if vals else None
        self.quality = {"methode": "automatique par fenêtres", "fenetres": len(self.pieces),
                        "erreur_m_approx": worst("erreur_m_approx"),
                        "erreur_deg": worst("erreur_deg"),
                        "camera_m": [round(float(v), 1) for v in self.center],
                        "detail": [p.quality for p in self.pieces]}
        # P1-635 : longueur suspecte seulement si la majorité des fenêtres contrôlées désigne la même
        checked = [p.quality for p in self.pieces if p.quality.get("longueur_controle")]
        sus = [q.get("longueur_suspecte_m") for q in checked]
        if checked:
            top = max(set(sus), key=sus.count)
            if top is not None and sus.count(top) * 2 > len(checked):
                self.quality["longueur_suspecte_m"] = top
        self._mid = np.array([(p.times[0] + p.times[-1]) / 2 for p in self.pieces])

    def piece_at(self, t):
        inside = [i for i, p in enumerate(self.pieces) if p.times[0] <= t <= p.times[-1]]
        cand = inside or range(len(self.pieces))
        return self.pieces[min(cand, key=lambda i: abs(self._mid[i] - t))]

    def camera_at(self, t):
        return self.piece_at(t).camera_at(t)

    def to_dict(self):
        return {"pieces": [p.to_dict() for p in self.pieces], "quality": self.quality}

    @staticmethod
    def from_dict(d):
        if "pieces" not in d:
            return CameraTrack.from_dict(d)
        pt = PiecewiseTrack([CameraTrack.from_dict(x) for x in d["pieces"]])
        pt.quality.update({k: v for k, v in d.get("quality", {}).items() if k not in pt.quality})
        return pt


FAST_STEP_S = float(os.getenv("AQUAMETRIC_CALIB_STEP", "0.8"))


def _calibrate_window(video, a0, b0, length, width, progress, log, kw):
    """R33 : une image toutes les 0,8 s au lieu de 0,4 s (moitié moins d'images à apparier et à ajuster ; la
    caméra d'un match tourne lentement). Si la fenêtre échoue à ce pas, nouvel essai au pas fin."""
    if "step_s" in kw or FAST_STEP_S <= 0.4:
        return auto_calibrate(video, a0, b0, length, width, progress=progress, log=log, **kw)
    try:
        return auto_calibrate(video, a0, b0, length, width, step_s=FAST_STEP_S, progress=progress, log=log, **kw)
    except AutoCalibError:
        return auto_calibrate(video, a0, b0, length, width, step_s=0.4, progress=progress, log=log, **kw)


def _window_job(args):
    """Une fenêtre de calibration dans un processus séparé ; l'avancement remonte par une file."""
    i, video, a0, b0, length, width, kw, q = args
    cv2.setNumThreads(1)

    def sub(p, m):
        try:
            q.put((i, p, m))
        except Exception:  # noqa: BLE001
            pass
    try:
        return i, _calibrate_window(video, a0, b0, length, width, sub, lambda *a: None, kw), None
    except AutoCalibError as e:
        return i, None, (str(e), e.partial)


def _windows_in_processes(video, bounds, start_s, end_s, overlap_s, length, width, workers, done, total,
                          progress, log, kw):
    import multiprocessing as mp
    ctx = mp.get_context("spawn")
    # un seul fil de calcul par processus (sinon les processus se disputent les cœurs)
    saved = {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")}
    for k in saved:
        os.environ[k] = "1"
    try:
        return _run_window_pool(ctx, video, bounds, start_s, end_s, overlap_s, length, width, workers, done,
                                total, progress, log, kw)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _run_window_pool(ctx, video, bounds, start_s, end_s, overlap_s, length, width, workers, done, total,
                     progress, log, kw):
    import queue as _queue
    from concurrent.futures import ProcessPoolExecutor
    with ctx.Manager() as man:
        q = man.Queue()
        jobs = [(i, str(video), max(start_s, a - overlap_s), min(end_s, b + overlap_s), length, width, kw, q)
                for i, (a, b) in enumerate(bounds)]
        out = {}
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
            futs = [pool.submit(_window_job, j) for j in jobs]
            while len(out) < len(futs):
                try:
                    i, p, m = q.get(timeout=0.5)
                    done[i] = p / 100
                    if progress:
                        a, b = bounds[i]
                        pct = 95 * sum(done[j] * (bounds[j][1] - bounds[j][0]) for j in done) / total
                        progress(int(pct), f"[{a:.0f}-{b:.0f} s] {m}")
                except _queue.Empty:
                    pass
                for f in futs:
                    if f.done() and f not in out.values():
                        i, tr, err = f.result()
                        out[i] = f
                        done[i] = 1.0
    results = []
    for i, (a, b) in enumerate(bounds):
        _, tr, err = out[i].result()
        if tr is not None:
            log(f"fenêtre {a:.0f}-{b:.0f} s : calibrée")
            results.append((a, b, tr))
        else:
            log(f"fenêtre {a:.0f}-{b:.0f} s : {err[0]}")
            results.append((a, b, AutoCalibError(err[0], err[1])))
    return results


def auto_calibrate_long(video, start_s=0.0, end_s=None, length=25.0, width=20.0, window_s=120.0,
                        overlap_s=8.0, progress=None, log=lambda *a: None, **kw):
    cap = open_video(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    from .videoinfo import duration_s
    dur = duration_s(cap, fps)  # P2-201 : None si le nombre d'images est illisible (jamais négatif)
    cap.release()
    end_s = dur if end_s is None else (min(end_s, dur) if dur else end_s)
    if not end_s:
        raise AutoCalibError("Durée de la vidéo illisible : préciser la fin de la plage à analyser.")
    total = max(1e-6, end_s - start_s)
    # fenêtres : la dernière absorbe un reste trop court
    bounds, t = [], start_s
    while t < end_s - 1e-6:
        e = min(end_s, t + window_s)
        if end_s - e < 0.5 * window_s:
            e = end_s
        bounds.append([t, e])
        t = e
    # R27 : les fenêtres sont indépendantes -> calculées en parallèle (chaque fil lit sa propre
    # portion de vidéo ; OpenCV et l'algèbre linéaire libèrent le verrou Python).
    import os
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from services.media import small_server
    workers = int(os.getenv("AQUAMETRIC_CALIB_WORKERS", "0") or 0) or (1 if small_server() else 0) or min(3, max(1, (os.cpu_count() or 2) // 2))
    proc_workers = int(os.getenv("AQUAMETRIC_CALIB_WORKERS", "0") or 0) or (1 if small_server() else 0) or \
        max(1, min(len(bounds), (os.cpu_count() or 2) - 1, 2))     # R45 : 2 processus au plus (mémoire vive)
    done = {i: 0.0 for i in range(len(bounds))}
    lock = threading.Lock()

    def one(i, a, b):
        a0, b0 = max(start_s, a - overlap_s), min(end_s, b + overlap_s)

        def sub(p, m):
            if not progress:
                return
            with lock:
                done[i] = p / 100
                pct = 95 * sum(done[j] * (bounds[j][1] - bounds[j][0]) for j in done) / total
                progress(int(pct), f"[{a:.0f}-{b:.0f} s] {m}")
        try:
            tr = _calibrate_window(video, a0, b0, length, width, sub, log, kw)
            log(f"fenêtre {a:.0f}-{b:.0f} s : calibrée")
            return (a, b, tr)
        except AutoCalibError as e:
            log(f"fenêtre {a:.0f}-{b:.0f} s : {e}")
            return (a, b, e)

    results = None
    if proc_workers > 1 and len(bounds) > 1 and os.getenv("AQUAMETRIC_CALIB_PROCESSES", "1") != "0":
        # R31 : fenêtres calculées dans des processus séparés (l'ajustement est du calcul Python : avec des
        # fils il reste limité à un seul cœur par le verrou Python)
        try:
            results = _windows_in_processes(video, bounds, start_s, end_s, overlap_s, length, width, proc_workers,
                                            done, total, progress, log, kw)
        except Exception as e:  # noqa: BLE001 - repli sur les fils (ex. environnement sans processus)
            log(f"calcul en processus impossible ({e}) : repli sur les fils")
            results = None
    if results is None and workers > 1 and len(bounds) > 1:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="t3d-calib") as pool:
            results = list(pool.map(lambda x: one(*x), [(i, a, b) for i, (a, b) in enumerate(bounds)]))
    elif results is None:
        results = [one(i, a, b) for i, (a, b) in enumerate(bounds)]   # (a, b, CameraTrack | AutoCalibError)
    ok = [r for r in results if isinstance(r[2], CameraTrack)]
    if not ok:
        first = results[0][2]
        raise AutoCalibError(f"aucune fenêtre n'a pu être calibrée ({first}).")
    # R32 : caméra sur son trépied, du côté proche du bassin (origine = coin le plus proche de la caméra) :
    #  - une fenêtre qui place la caméra de l'autre côté du bassin (solution miroir) est rejetée ;
    #  - le centre commun est la médiane des fenêtres cohérentes entre elles (à moins de 3 m) ;
    #  - une fenêtre que ce centre n'explique pas n'est plus gardée avec son propre centre : elle est
    #    raccordée à une fenêtre juste voisine, comme une fenêtre non calibrée.
    def _reject(i, why):
        a, b, tr = results[i]
        log(f"fenêtre {a:.0f}-{b:.0f} s : {why} -> raccordée à une voisine")
        results[i] = (a, b, AutoCalibError(why, getattr(tr, "_partial", None)))

    for i, (a, b, r) in enumerate(results):
        if isinstance(r, CameraTrack) and float(r.center[1]) > width / 2:
            _reject(i, f"caméra placée de l'autre côté du bassin ({np.round(r.center, 1).tolist()})")
    ok = [r for r in results if isinstance(r[2], CameraTrack)]
    if len(ok) > 1:
        cs = np.array([r[2].center for r in ok])
        Cm = np.median(cs, axis=0)
        inl = np.linalg.norm(cs - Cm, axis=1) <= 3.0
        if inl.sum() >= 1:
            Cm = np.median(cs[inl], axis=0)
        log(f"centre caméra par fenêtre : {[list(np.round(c, 1)) for c in cs]} -> {list(np.round(Cm, 1))}")
        before = list(results)
        for i, (a, b, r) in enumerate(results):
            if isinstance(r, CameraTrack) and not _refit_fixed_center(r, Cm, log):
                _reject(i, f"position de caméra incompatible avec le trépied ({np.round(r.center, 1).tolist()})")
        ok = [r for r in results if isinstance(r[2], CameraTrack)]
        if not ok:
            if os.getenv("AQUAMETRIC_WORLD_FIT", "1") == "0":
                raise AutoCalibError("aucune fenêtre cohérente avec une caméra fixe.")
            # R35 : aucune fenêtre n'accepte le centre commun (Q4 réel : deux fenêtres à plus de 3 m l'une de
            # l'autre). Les rotations de chaque fenêtre restent bonnes : on les garde, et le calage du
            # bassin (plan d'eau + plots) retrouve ensuite un centre unique pour tout le fichier.
            log("centres des fenêtres incohérents : gardés, le calage du bassin fixera le centre")
            results = before
            ok = [r for r in results if isinstance(r[2], CameraTrack)]
    feats, rng = _Features(), np.random.default_rng(0)
    pieces = []
    for a, b, r in results:
        if isinstance(r, CameraTrack):
            pieces.append(r)
            continue
        if r.partial is None:
            log(f"fenêtre {a:.0f}-{b:.0f} s : ignorée (mouvements caméra non suivis)")
            continue
        refs = sorted(ok, key=lambda x: abs((x[0] + x[1]) / 2 - (a + b) / 2))
        linked = None
        for ra, rb, ref in refs[:3]:
            linked = _link_to(r.partial, ref, feats, rng)
            if linked is not None:
                log(f"fenêtre {a:.0f}-{b:.0f} s : raccordée à {ra:.0f}-{rb:.0f} s "
                    f"({linked.quality['raccord_paires']} paires, dispersion {linked.quality['raccord_dispersion_deg']}°)")
                break
        if linked is None:
            log(f"fenêtre {a:.0f}-{b:.0f} s : raccord impossible, ignorée")
            continue
        pieces.append(linked)
    if progress:
        progress(100, "Calibration auto terminée")
    return pieces[0] if len(pieces) == 1 else PiecewiseTrack(pieces)
