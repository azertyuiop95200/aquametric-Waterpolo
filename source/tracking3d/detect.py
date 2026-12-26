"""Détection des bonnets (3 classes : équipe A, équipe B, gardiennes) et du ballon.

Méthode par défaut : segmentation couleur HSV + filtre de taille géométrique (le rayon
observé doit correspondre au rayon attendu d'un bonnet à cet endroit de la piscine,
calculé par le modèle caméra). Cela élimine la majorité des reflets et de l'écume.

Option : si `ultralytics` est installé et un modèle YOLO fourni, les détections de
personnes servent de candidats et la couleur du haut de la boîte décide de la classe.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import os

import cv2
import numpy as np

from .camera import Camera
from .config import Config, ColorRange


@dataclass
class Detection:
    cls: str            # "A", "B", "GK", "ball"
    u: float
    v: float
    r_px: float
    score: float
    X: np.ndarray       # position 3D estimée (m) : bonnet à Z=cap_height, ballon à Z=hand_height


def color_mask(hsv, cr: ColorRange):
    m = np.zeros(hsv.shape[:2], np.uint8)
    for r in cr.ranges:
        lo = np.array(r[:3], np.uint8)
        hi = np.array(r[3:], np.uint8)
        m |= cv2.inRange(hsv, lo, hi)
    return m


class ColorSegmenter:
    """Toutes les couleurs (bonnets A et B, gardiennes, ballon) en une passe (R29).

    Chaque plage HSV est un pavé [hmin,hmax]×[smin,smax]×[vmin,vmax] : elle est séparable. On donne un bit à
    chaque plage et trois tables (une par canal) disent, pour chaque valeur, quels pavés la contiennent ; le
    ET des trois tables donne en une fois l'appartenance à toutes les plages. Résultat identique à
    cv2.inRange plage par plage, environ 3 fois plus rapide (8 plages = 8 passes d'inRange -> 3 LUT)."""

    def __init__(self, colors: dict):
        self.names = list(colors)
        ranges = [(name, r) for name in self.names for r in colors[name].ranges]
        self.groups = []                     # par paquets de 8 plages (un octet)
        for g0 in range(0, len(ranges), 8):
            chunk = ranges[g0:g0 + 8]
            luts = [np.zeros(256, np.uint8) for _ in range(3)]
            bits = {name: 0 for name in self.names}
            for b, (name, r) in enumerate(chunk):
                for c in range(3):
                    lo, hi = int(r[c]), int(r[c + 3])
                    luts[c][max(0, lo):min(255, hi) + 1] |= np.uint8(1 << b)
                bits[name] |= 1 << b
            self.groups.append((luts, bits))

    def masks(self, hsv) -> dict:
        h, s, v = cv2.split(hsv)
        out = {name: None for name in self.names}
        for luts, bits in self.groups:
            m = cv2.bitwise_and(cv2.bitwise_and(cv2.LUT(h, luts[0]), cv2.LUT(s, luts[1])), cv2.LUT(v, luts[2]))
            for name, b in bits.items():
                if not b:
                    continue
                mk = cv2.compare(cv2.bitwise_and(m, np.full_like(m, b)) if b != 0xFF else m, 0, cv2.CMP_GT)
                out[name] = mk if out[name] is None else cv2.bitwise_or(out[name], mk)
        for name in self.names:
            if out[name] is None:
                out[name] = np.zeros(hsv.shape[:2], np.uint8)
        return out


_Z_NEAR = 0.05   # m : plan proche de la caméra (tout point plus près ou derrière est hors de l'image)

_BOX_EDGES = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
_QUAD_EDGES = [(0, 1), (1, 2), (2, 3), (3, 0)]


def _cam_coords(cam: Camera, X):
    X = np.asarray(X, float).reshape(-1, 3)
    return X @ np.asarray(cam.R).T + np.asarray(cam.t).reshape(1, 3)


def _to_px(cam: Camera, Xc):
    x = np.asarray(Xc, float) @ np.asarray(cam.K).T
    return x[:, :2] / x[:, 2:3]


def _front_points(cam: Camera, X, edges):
    """Sommets d'un volume / polygone CONVEXE coupé par le plan proche de la caméra, projetés en pixels.
    Caméra qui pivote ou zoome : une partie du bassin peut être derrière elle. Projeter ces points
    tels quels les renvoie en miroir et donne un masque faux (jusqu'à 70 % de l'image) ; ici on garde
    les sommets devant la caméra et les intersections des arêtes avec le plan proche (découpe exacte)."""
    Xc = _cam_coords(cam, X)
    z = Xc[:, 2]
    pts = [Xc[i] for i in range(len(Xc)) if z[i] >= _Z_NEAR]
    for i, j in edges:
        if (z[i] >= _Z_NEAR) != (z[j] >= _Z_NEAR):
            a = (_Z_NEAR - z[i]) / (z[j] - z[i])
            pts.append(Xc[i] + a * (Xc[j] - Xc[i]))
    if not pts:
        return np.zeros((0, 2))
    P = _to_px(cam, np.array(pts))
    return P[np.all(np.isfinite(P), axis=1)]


def _in_front(cam: Camera, X):
    return bool(_cam_coords(cam, X)[0, 2] > _Z_NEAR)


def _clip_polygon_rect(poly, x0, y0, x1, y1):
    """Découpe exacte (Sutherland-Hodgman) d'un polygone convexe par un rectangle : contrairement au
    bornage des coordonnées une à une, la forme du polygone dans l'image n'est pas déformée."""
    out = [tuple(p) for p in poly]
    for axis, bound, keep_le in ((0, x0, False), (0, x1, True), (1, y0, False), (1, y1, True)):
        if not out:
            break
        src, out = out, []
        inside = (lambda p: p[axis] <= bound) if keep_le else (lambda p: p[axis] >= bound)
        for k, cur in enumerate(src):
            prev = src[k - 1]
            if inside(cur) != inside(prev):
                a = (bound - prev[axis]) / (cur[axis] - prev[axis])
                out.append((prev[0] + a * (cur[0] - prev[0]), prev[1] + a * (cur[1] - prev[1])))
            if inside(cur):
                out.append(cur)
    return np.array(out, float).reshape(-1, 2)


def _fill_convex(mask, P):
    """Remplit l'enveloppe convexe des pixels P (découpée à l'image élargie) dans mask."""
    if len(P) < 3:
        return
    h, w = mask.shape
    hull = cv2.convexHull(P.astype(np.float32)).reshape(-1, 2)
    poly = _clip_polygon_rect(hull, -w, -h, 2 * w, 2 * h)
    if len(poly) >= 3:
        cv2.fillPoly(mask, [np.round(poly).astype(np.int32)], 255)


def _clip_segment(cam: Camera, A, B, w, h):
    """Segment 3D -> segment pixel (partie devant la caméra, découpée au rectangle de l'image élargie,
    Liang-Barsky) ; None s'il n'est pas visible."""
    Ac, Bc = _cam_coords(cam, [A, B])
    if Ac[2] < _Z_NEAR and Bc[2] < _Z_NEAR:
        return None
    if Ac[2] < _Z_NEAR or Bc[2] < _Z_NEAR:
        a = (_Z_NEAR - Ac[2]) / (Bc[2] - Ac[2])
        M = Ac + a * (Bc - Ac)
        Ac, Bc = (M, Bc) if Ac[2] < _Z_NEAR else (Ac, M)
    p, q = _to_px(cam, np.array([Ac, Bc]))
    d = q - p
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-d[0], p[0] + w), (d[0], 2 * w - p[0]), (-d[1], p[1] + h), (d[1], 2 * h - p[1])):
        if pk == 0:
            if qk < 0:
                return None
            continue
        r = qk / pk
        if pk < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return None
    return p + t0 * d, p + t1 * d


def field_masks(cam: Camera, cfg: Config):
    """Masque du plan d'eau (+1 m de marge) et masque 'volume' (jusqu'à 5 m de haut) pour le ballon."""
    w, h = cam.image_size
    L, W = cfg.pool.length, cfg.pool.width
    m = 1.0
    ground = np.array([[-m, -m, 0], [L + m, -m, 0], [L + m, W + m, 0], [-m, W + m, 0]])
    water = np.zeros((h, w), np.uint8)
    _fill_convex(water, _front_points(cam, ground, _QUAD_EDGES))
    box = np.concatenate([ground, ground + [0, 0, 5.0]])
    vol = np.zeros((h, w), np.uint8)
    _fill_convex(vol, _front_points(cam, box, _BOX_EDGES))
    return water, vol


def goal_mask(cam: Camera, cfg: Config, margin_m=0.25):
    """Zone des cadres de but (blancs) à ignorer pour les bonnets blancs/bleus. Un but en partie hors champ
    ou derrière la caméra (caméra qui pivote) garde sa partie visible masquée."""
    w, h = cam.image_size
    L, W, gw, gh = cfg.pool.length, cfg.pool.width, cfg.pool.goal_width, cfg.pool.goal_height
    m = np.zeros((h, w), np.uint8)
    for gx in (0.0, L):
        frame = np.array([[gx, W / 2 - gw / 2, 0], [gx, W / 2 - gw / 2, gh], [gx, W / 2 + gw / 2, gh],
                          [gx, W / 2 + gw / 2, 0]], float)
        for A, B in zip(frame[:-1], frame[1:]):
            seg = _clip_segment(cam, A, B, w, h)
            if seg is None:
                continue
            Xc = _cam_coords(cam, (A + B) / 2)[0]
            r = cam.apparent_radius_px((A + B) / 2, margin_m) if Xc[2] >= _Z_NEAR else 3
            r = int(min(100, max(3, r))) if np.isfinite(r) else 3
            cv2.line(m, tuple(int(round(v)) for v in seg[0]), tuple(int(round(v)) for v in seg[1]), 255, 2 * r)
    return m


def contrast_mask(bgr, water, caps, thr=38.0):
    """Ballon de couleur inconnue : pixels nettement différents de l'eau (teinte ou luminosité, en Lab), hors
    bonnets. Couvre ballons multicolores, orange, bleus, blancs rayés… ; le tri appris choisit ensuite."""
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    w = lab[::4, ::4][water[::4, ::4] > 0]
    if len(w) < 50:
        return np.zeros(bgr.shape[:2], np.uint8)
    ref = np.median(w, axis=0).astype(np.float32)
    d = cv2.absdiff(lab, np.full_like(lab, ref.astype(np.uint8))).astype(np.float32)
    dist = 0.4 * d[..., 0] + d[..., 1] + d[..., 2]
    m = (dist > thr).astype(np.uint8) * 255
    excl = cv2.dilate(caps, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    m = cv2.bitwise_and(m, cv2.bitwise_not(excl))
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))


def _widen(cr):
    """Plage de couleur de bonnet élargie : sombre -> V max + 27 (jusqu'à 85) ; clair peu saturé -> S max + 10."""
    from .config import ColorRange
    out = []
    for r in cr.ranges:
        h0, s0, v0, h1, s1, v1 = r
        if v1 <= 100:
            v1 = min(85, v1 + 27)
        if s1 <= 80 and v0 >= 90:
            s1 = min(80, s1 + 10)
        out.append([h0, s0, v0, h1, s1, v1])
    return ColorRange(out)


class Detector:
    def __init__(self, cam: Camera, cfg: Config, yolo_model: str | None = None):
        self.cam, self.cfg = cam, cfg
        self.water_mask, self.volume_mask = field_masks(cam, cfg)
        self.cap_mask = cv2.bitwise_and(self.water_mask, cv2.bitwise_not(goal_mask(cam, cfg)))
        # carte des objets jaunes immobiles (plots, publicités) pour ne pas les prendre pour le ballon
        self.static_cell = 6
        self.static_map = np.zeros((cam.image_size[1] // 6 + 1, cam.image_size[0] // 6 + 1), np.float32)
        # P2-310 : caméra mobile (panoramique / zoom) — un objet jaune fixe du décor (flotteurs de la ligne d'eau,
        # publicité) se déplace À L'IMAGE ; la carte en pixels de l'image courante ne le reconnaissait jamais
        # (banc P2-305 : ~1,5 faux ballon par image). Avec ``static_ref`` (caméra fixe de référence, même centre),
        # la carte est tenue dans les pixels de cette caméra (étendue d'une image de chaque côté).
        self.static_ref = None
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        # fermeture adaptée à la taille des bonnets : bouche les chiffres sans souder deux bonnets voisins
        r_mid = float(cam.apparent_radius_px([cfg.pool.length / 2, cfg.pool.width / 2, cfg.cap_height_m],
                                             cfg.cap_radius_m))
        # Caméra aberrante au premier instant (centre du bassin derrière l'objectif ou collé à lui) :
        # rayon infini ou négatif -> noyau de 10^15 pixels et plantage mémoire (Q2 réel). Borné.
        r_mid = r_mid if np.isfinite(r_mid) and 0 < r_mid < 400 else 0.0
        k = min(int(round(0.7 * r_mid)) | 1, 41)
        self.close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)) if k >= 5 else None
        self._mask_cam = cam
        self._refresh_geometry()
        self.yolo = None
        if yolo_model:
            try:
                from ultralytics import YOLO  # type: ignore
                self.yolo = YOLO(yolo_model)
            except Exception as e:  # pragma: no cover
                print(f"[detect] YOLO indisponible ({e}) -> détection couleur seule")

    # --- accélération (R27) ----------------------------------------------------------------
    def _corners(self, cam):
        L, W = self.cfg.pool.length, self.cfg.pool.width
        return cam.project(np.array([[0, 0, 0], [L, 0, 0], [L, W, 0], [0, W, 0], [0, 0, 5.0], [L, W, 5.0]], float))

    @staticmethod
    def _roi_of(mask):
        """Cadre englobant la zone utile (bassin + 5 m de hauteur). Tout ce qui est dehors est de toute
        façon masqué : ne traiter que ce cadre donne exactement les mêmes détections, plus vite."""
        x, y, w, h = cv2.boundingRect(mask)
        if w == 0 or h == 0:
            return None
        H, Wd = mask.shape
        return None if w * h > 0.9 * H * Wd else (x, y, x + w, y + h)

    def _refresh_geometry(self):
        self._mask_key = self._corners(self.cam)
        self._roi = self._roi_of(self.volume_mask)

    def clone(self):
        """Copie pour un fil de détection parallèle : masques propres, carte des objets fixes partagée
        (lue et mise à jour seulement par filter_static, dans le fil principal)."""
        import copy
        return copy.copy(self)

    def set_camera(self, cam: Camera):
        self.cam = cam
        self._r_mid = None
        self._mask_cam = cam                # caméra pour laquelle les masques plein cadre sont calculés
        self.water_mask, self.volume_mask = field_masks(cam, self.cfg)
        self.cap_mask = cv2.bitwise_and(self.water_mask, cv2.bitwise_not(goal_mask(cam, self.cfg)))
        self._refresh_geometry()

    def set_camera_if_moved(self, cam: Camera, tol_px: float = 1.0):
        """Caméra mobile : les masques plein cadre ne sont recalculés que si le bassin a bougé de plus
        d'un pixel à l'image ; sinon seule la caméra (rétroprojection exacte) est remplacée."""
        key = self._corners(cam)
        if not (np.all(np.isfinite(key)) and np.all(np.isfinite(self._mask_key))) or \
                np.abs(key - self._mask_key).max() > tol_px:
            self.set_camera(cam)
        else:
            self.cam = cam

    def mask_planner(self, tol_px: float = 1.0):
        """P2-1237 : même règle que set_camera_if_moved, mais seulement la décision (quelle caméra porte les masques),
        appliquée dans l'ordre des images par le fil principal. Les fils de détection reçoivent cette caméra
        (``use_masks_of``) : les masques d'une image ne dépendent plus des images qu'un fil a vues avant elle
        (masques différents de centaines de pixels selon la répartition, mesuré), donc le résultat ne dépend
        plus du nombre de fils ni de l'ordonnancement."""
        state = {"cam": self._mask_cam, "key": self._mask_key}

        def plan(cam: Camera) -> Camera:
            key, prev = self._corners(cam), state["key"]
            if not (np.all(np.isfinite(key)) and np.all(np.isfinite(prev))) or np.abs(key - prev).max() > tol_px:
                state["cam"], state["key"] = cam, key
            return state["cam"]
        return plan

    def use_masks_of(self, mask_cam: Camera, cam: Camera):
        """Masques de ``mask_cam`` (choisie par ``mask_planner``), rétroprojection exacte par ``cam``."""
        if self._mask_cam is not mask_cam:
            self.set_camera(mask_cam)
        self.cam = cam

    def use_static_reference(self, ref_cam: Camera):
        """P2-310 : carte des objets jaunes fixes tenue dans les pixels d'une caméra fixe de référence (caméra
        mobile de même centre optique) ; elle couvre une image de plus de chaque côté."""
        w, h = ref_cam.image_size
        self.static_ref = ref_cam
        self.static_map = np.zeros((3 * (h // self.static_cell + 1), 3 * (w // self.static_cell + 1)), np.float32)

    def _static_ij(self, d):
        """Case de la carte des objets fixes pour une détection (None : hors de la carte)."""
        if self.static_ref is None:
            u, v, ou, ov = d.u, d.v, 0, 0
        else:
            if not _in_front(self.static_ref, d.X):
                return None
            u, v = self.static_ref.project(np.asarray(d.X, float)[None])[0]
            if not (np.isfinite(u) and np.isfinite(v)):
                return None
            ou, ov = self.static_map.shape[1] // 3, self.static_map.shape[0] // 3
        i, j = int(v) // self.static_cell + ov, int(u) // self.static_cell + ou
        if not (0 <= i < self.static_map.shape[0] and 0 <= j < self.static_map.shape[1]):
            return None
        return i, j

    def warmup(self, frames, cams=None):
        """Repère les objets jaunes fixes (plots, pubs) sur un échantillon d'images réparties
        dans la vidéo : présents à la même place sur > 40 % des images -> jamais le ballon.
        ``cams`` (caméra mobile) : la caméra de chaque image ; à utiliser avec ``use_static_reference``.
        ``frames`` peut être un générateur (P1-833 : une image en mémoire à la fois), ``cams`` rempli au fil de l'eau."""
        seen = 0
        cnt = np.zeros_like(self.static_map)
        cam0 = self.cam
        for idx, fr in enumerate(frames):
            seen += 1
            if cams is not None:
                self.set_camera_if_moved(cams[idx])
            hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)
            m = color_mask(hsv, self.cfg.ball) & self.volume_mask
            hit = np.zeros_like(cnt, bool)
            for d in self._blobs(m, "ball", self.cfg.hand_height_m, self.cfg.ball_radius_m, 30):
                ij = self._static_ij(d)
                if ij is not None:
                    hit[ij] = True
            cnt += hit
        if cams is not None:
            self.set_camera_if_moved(cam0)
        if seen:
            perm = cnt > 0.4 * seen
            self.static_map[perm] = 1e6
        return int(perm.sum()) if seen else 0

    # ----------------------------------------------------------------------------
    def _blobs(self, mask, cls, z, radius_m, max_n, x0=0, y0=0, hsv=None, white=False, partial=False):
        """partial : ballon multicolore (panneaux) — la couleur cherchée ne couvre qu'une partie du disque."""
        cfg = self.cfg
        hx0, hy0 = x0, y0                       # origine de « hsv » (cadre de détection)
        # R28 : ne travailler que sur le cadre englobant les pixels de la couleur (souvent une petite partie de
        # l'image) ; résultat identique, beaucoup moins de pixels à traiter.
        if not cv2.countNonZero(mask):
            return []
        bx, by, bw0, bh0 = cv2.boundingRect(mask)
        pad = 2 * max(self.kernel.shape[0], self.close_kernel.shape[0] if self.close_kernel is not None else 0)
        H0, W0 = mask.shape[:2]
        cx0, cy0 = max(0, bx - pad), max(0, by - pad)
        cx1, cy1 = min(W0, bx + bw0 + pad), min(H0, by + bh0 + pad)
        mask = mask[cy0:cy1, cx0:cx1]
        x0, y0 = x0 + cx0, y0 + cy0
        line_lab = line_stats = None
        if cls == "ball":
            # P2-310 : flotteurs jaunes d'une ligne d'eau = trait fin morcelé par la compression ; chaque morceau a
            # la taille d'un ballon lointain (banc P2-305 : ~1,5 faux ballon par image, invisible à la carte des
            # objets fixes dès que la caméra panoramique). Morceaux recollés (dilatation 3x3) : un morceau d'un
            # trait long et fin n'est pas un ballon.
            line_n, line_lab, line_stats, _ = cv2.connectedComponentsWithStats(
                cv2.dilate(mask, np.ones((3, 3), np.uint8)), 8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        if cls != "ball" and self.close_kernel is not None:
            # boucher les chiffres du bonnet pour obtenir le disque complet (centre et rayon justes)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self.close_kernel)
        n, lab, stats, cent = cv2.connectedComponentsWithStats(mask, 8)
        out = []
        lo, hi = cfg.size_tolerance
        for i in range(1, n):
            area = stats[i, cv2.CC_STAT_AREA]
            if area < 4:
                continue
            u, v = cent[i]
            u, v = float(u + x0), float(v + y0)
            bw, bh = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
            r_obs = np.sqrt(area / np.pi)
            X = self.cam.backproject_to_height([u, v], z)
            if not np.all(np.isfinite(X)) or not _in_front(self.cam, X):
                continue   # pixel au-dessus de l'horizon du plan visé : le point « trouvé » est derrière la caméra
            # R29 : rien hors du bassin (public, bancs, bord) — 1 m de marge pour les bonnets, 2 m pour le ballon
            def _inside(P):
                if not (np.all(np.isfinite(P)) and _in_front(self.cam, P)):
                    return False
                if cls == "ball" and partial:
                    # ballon multicolore : ballons de réserve, panneaux et tableau d'affichage sont sur la plage ->
                    # ballon dans l'eau seulement (en x, l'eau dépasse les lignes de but d'environ 1 à 2,5 m)
                    mx, my0, my1 = 2.7, 0.4, 0.4
                elif cls == "ball":
                    mx, my0, my1 = 3.0, 3.0, 3.0
                else:
                    # bord proche (côté caméra) : têtes des arbitres et des entraîneurs -> 0,3 m seulement
                    mx, my0, my1 = 1.0, 0.3, 1.0
                return bool(-mx <= P[0] <= cfg.pool.length + mx and -my0 <= P[1] <= cfg.pool.width + my1)

            if not _inside(X):
                continue
            r_exp = float(self.cam.apparent_radius_px(X, radius_m))
            ratio = r_obs / max(r_exp, 1e-3)
            aspect0 = min(bw, bh) / max(bw, bh)
            fill0 = area / float(bw * bh)
            if white and cls != "ball" and (ratio >= hi or aspect0 < 0.5 or fill0 < 0.5):
                # R37 : un bonnet blanc se colle au corps clair, aux bras et à l'écume en une seule grande tache
                # (Q2 réel : 2 bonnets blancs trouvés sur 6). On cherche dans la tache des disques pleins de la
                # taille d'un bonnet (maxima de la transformée de distance).
                top, left = stats[i, cv2.CC_STAT_TOP], stats[i, cv2.CC_STAT_LEFT]
                comp = (lab[top:top + bh, left:left + bw] == i).astype(np.uint8)
                dist = cv2.distanceTransform(comp, cv2.DIST_L2, 3)
                for _ in range(4):
                    k = int(np.argmax(dist))
                    py, px = divmod(k, dist.shape[1])
                    dmax = float(dist[py, px])
                    uu, vv_ = float(px + left + x0), float(py + top + y0)
                    Xs = self.cam.backproject_to_height([uu, vv_], z)
                    if not np.all(np.isfinite(Xs)):
                        break
                    re = float(self.cam.apparent_radius_px(Xs, radius_m))
                    if dmax < 0.7 * re:
                        break
                    rr = int(max(1, round(1.4 * re)))
                    dist[max(0, py - rr):py + rr + 1, max(0, px - rr):px + rr + 1] = 0
                    if dmax > 1.8 * re:
                        continue                   # tache pleine bien plus grosse qu'un bonnet : écume
                    if not (0.0 <= Xs[0] <= cfg.pool.length and 0.0 <= Xs[1] <= cfg.pool.width):
                        continue                   # strictement dans l'eau (plage, poteaux de but exclus)
                    if hsv is None:
                        continue
                    oy, ox = int(vv_) - hy0, int(uu) - hx0
                    r0 = int(max(1, re))
                    patch = hsv[max(0, oy - r0):oy + r0 + 1, max(0, ox - r0):ox + r0 + 1, 2]
                    if patch.size and (patch >= 250).mean() > 0.8:
                        continue                   # reflet saturé
                    # un bonnet est entouré d'eau : couronne de 2 à 3 rayons majoritairement bleu-vert saturé
                    R3 = int(3 * re) + 1
                    ring = hsv[max(0, oy - R3):oy + R3 + 1, max(0, ox - R3):ox + R3 + 1]
                    if ring.size == 0:
                        continue
                    yy, xx = np.mgrid[0:ring.shape[0], 0:ring.shape[1]]
                    rr2 = (yy - (oy - max(0, oy - R3))) ** 2 + (xx - (ox - max(0, ox - R3))) ** 2
                    sel = (rr2 >= (2 * re) ** 2) & (rr2 <= (3 * re) ** 2)
                    if sel.sum() < 6:
                        continue
                    hh, ss = ring[..., 0][sel], ring[..., 1][sel]
                    if ((hh >= 70) & (hh <= 110) & (ss >= 50)).mean() < 0.35:
                        continue
                    sc_ = 0.6 * float(np.exp(-abs(np.log(max(dmax, 1e-3) / re))))
                    out.append(Detection(cls, uu, vv_, re, sc_, Xs))
                continue
            fill = area / float(bw * bh)
            aspect = min(bw, bh) / max(bw, bh)
            if cls == "ball" and partial:
                # seul un panneau peut être visible (≈ 15 % du disque) ; le tri appris fait le reste
                ok = 0.15 < ratio < hi * 1.6
            elif cls == "ball":
                # le ballon en l'air est plus proche de la caméra -> peut paraître plus gros
                ok = lo * 0.8 < ratio < hi * 1.6
            else:
                ok = lo < ratio < hi
            if not ok or aspect < (0.25 if partial else 0.35) or fill < (0.25 if partial else 0.35):
                continue
            if line_lab is not None:
                li = int(line_lab[int(round(cent[i][1])), int(round(cent[i][0]))])
                if li > 0:
                    lw, lh = int(line_stats[li, cv2.CC_STAT_WIDTH]), int(line_stats[li, cv2.CC_STAT_HEIGHT])
                    if max(lw, lh) > 4.0 * max(2.0 * r_exp, 4.0) and min(lw, lh) < 0.35 * max(lw, lh):
                        continue
            if white:
                # R33 : bonnets blancs contre reflets et écume (vus sur le match réel) : un bonnet est un disque
                # plein, mat, de la taille attendue ; un reflet est irrégulier, petit et saturé de lumière
                if aspect < 0.5 or fill < 0.5 or ratio < 0.6:
                    continue
                if hsv is not None:
                    comp = lab[stats[i, cv2.CC_STAT_TOP]:stats[i, cv2.CC_STAT_TOP] + bh,
                               stats[i, cv2.CC_STAT_LEFT]:stats[i, cv2.CC_STAT_LEFT] + bw] == i
                    oy, ox = y0 - hy0 + stats[i, cv2.CC_STAT_TOP], x0 - hx0 + stats[i, cv2.CC_STAT_LEFT]
                    vv = hsv[oy:oy + bh, ox:ox + bw, 2]
                    if vv.shape == comp.shape and comp.any() and (vv[comp] >= 250).mean() > 0.8:
                        continue
            score = aspect * min(fill / 0.785, 1.0) * np.exp(-abs(np.log(ratio)))
            out.append(Detection(cls, float(u), float(v), float(r_obs), float(score), X))
        out.sort(key=lambda d: -d.score)
        return out[:max_n]

    def detect(self, frame):
        dets, balls = self.detect_raw(frame)
        return dets + self.filter_static(balls)

    def detect_raw(self, frame, hints=None):
        """Détections d'une image, sans l'état temporel du ballon : utilisable en parallèle.
        hints (R50) : liste (u, v, r) des joueuses déjà suivies : les bonnets ne sont alors cherchés qu'autour
        d'elles (image « légère », entre deux images complètes) ; le ballon reste cherché partout."""
        cfg = self.cfg
        roi = getattr(self, "_roi", None) if self.yolo is None else None
        x0 = y0 = 0
        cap_mask, water, volume = self.cap_mask, self.water_mask, self.volume_mask
        full = frame
        if roi is not None:
            x0, y0, x1, y1 = roi
            frame = frame[y0:y1, x0:x1]
            cap_mask, water, volume = cap_mask[y0:y1, x0:x1], water[y0:y1, x0:x1], volume[y0:y1, x0:x1]
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        dets = []
        seg = getattr(self, "_segmenter", None)
        if seg is None:
            cols = {"A": cfg.team_a.cap, "B": cfg.team_b.cap, "GK": cfg.goalkeeper_cap}
            if getattr(self, "cap_sorter", None) is not None:
                # R41 : avec le tri appris, plages de couleur élargies (le tri rejette le surplus). Mesuré sur
                # 124 bonnets étiquetés : bonnets foncés V médian 63 (10e centile 57) alors que « noir »
                # s'arrêtait à 55 ; bonnets blancs S jusqu'à 54-70 (liseré jaune, ombre).
                cols["A"] = _widen(cfg.team_a.cap)
                cols["B"] = _widen(cfg.team_b.cap)
            if cfg.ball.ranges:
                cols["ball"] = cfg.ball
            seg = self._segmenter = ColorSegmenter(cols)
        cm = seg.masks(hsv)
        cap_sorter = getattr(self, "cap_sorter", None)
        if isinstance(hints, str) and hints == "ballon":
            # R52 : image « ballon seul » (entre deux images de bonnets) : le ballon est cherché partout
            return self._finish(dets, frame, full, hsv, cm, water, volume, x0, y0)
        if cap_sorter is not None and getattr(cap_sorter, "gen", 1) >= 2:
            # R44 : tous les objets non-eau de la taille d'une tête sont candidats ; le tri appris décide
            try:
                dets += self._caps_v2(full, hsv, cap_mask, x0, y0, cap_sorter, hints=hints)
            except (cv2.error, MemoryError, ValueError):
                pass                       # image inexploitable (caméra aberrante) : aucune joueuse plutôt qu'un échec
            return self._finish(dets, frame, full, hsv, cm, water, volume, x0, y0)
        mA = cm["A"] & cap_mask
        mB = cm["B"] & cap_mask
        mG = cm["GK"] & water
        foam = getattr(cfg, "profil", "site") == "local"      # R33 / R37 : filtres bonnets blancs / écume
        nmax = 25 if cap_sorter is not None else 12
        dA = self._blobs(mA, "A", cfg.cap_height_m, cfg.cap_radius_m, nmax, x0, y0, hsv=hsv, white=foam and _is_white(cfg.team_a.cap.ranges))
        dB = self._blobs(mB, "B", cfg.cap_height_m, cfg.cap_radius_m, nmax, x0, y0, hsv=hsv, white=foam and _is_white(cfg.team_b.cap.ranges))
        dA, dB = same_team_nms(dA), same_team_nms(dB)
        dG = [d for d in self._blobs(mG, "GK", cfg.cap_height_m, cfg.cap_radius_m, 6, x0, y0)
              if in_goalkeeper_zone(d.X, cfg.pool)][:4]
        if cap_sorter is not None:
            # R41 : tri appris des bonnets (écume, lignes du fond, maillots… écartés ; équipe corrigée)
            cand = dA + dB + dG
            keep = []
            for d, (c, p) in zip(cand, cap_sorter.classify(full, cand)):
                if c is not None:
                    keep.append(replace(d, cls=c, score=p))
            dA = same_team_nms([d for d in keep if d.cls == "A"])
            dB = same_team_nms([d for d in keep if d.cls == "B"])
            dG = [d for d in keep if d.cls == "GK"][:2]
        dets += suppress_cap_numbers(dA, dB) + suppress_cap_numbers(dB, dA)
        dets += dG
        return self._finish(dets, frame, full, hsv, cm, water, volume, x0, y0)

    def _finish(self, dets, frame, full, hsv, cm, water, volume, x0, y0):
        cfg = self.cfg
        if self.yolo is not None:
            # Fusion : le réseau retrouve des joueuses dont le bonnet est mal segmenté (reflets, contre-jour) ;
            # la couleur garde celles que le réseau rate (têtes seules hors de l'eau). Doublons fusionnés.
            dets = merge_detections(dets, self._detect_yolo(full, hsv))
        if cfg.ball.ranges:
            mBall = cm["ball"] & volume
        else:
            mBall = contrast_mask(frame, water, cm["A"] | cm["B"] | cm["GK"]) & volume
        multi = len(cfg.ball.ranges) >= 2
        if multi:
            # ballon multicolore : seulement sur l'eau ou juste au-dessus (plots, ballons de réserve, tribune et
            # publicités exclus — vus sur les planches d'étiquetage)
            wd = getattr(self, "_water_dil", None)
            if wd is None or wd[0] is not water:
                wd = (water, cv2.dilate(water, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))))
                self._water_dil = wd
            mBall = cv2.bitwise_and(mBall, wd[1])
            # les bonnets rouges des gardiennes ne sont pas le ballon : on efface seulement les gardiennes
            # réellement détectées (le rouge du ballon a la même teinte que leur bonnet)
            mBall = mBall.copy()
            for d_ in dets:
                if d_.cls == "GK":
                    cv2.circle(mBall, (int(d_.u - x0), int(d_.v - y0)), int(1.3 * d_.r_px) + 2, 0, -1)
        balls = self._blobs(mBall, "ball", cfg.hand_height_m, cfg.ball_radius_m, 40 if multi else 8, x0, y0,
                            partial=multi)
        return dets, balls

    @staticmethod
    def drop_caps_on_ball(caps, balls, ball_thr=0.8, keep_cap=0.97):
        """R48 : le ballon (blanc, rouge et bleu) ressemble à un bonnet. Un « bonnet » posé sur un ballon que le
        tri du ballon reconnaît sûrement (≥ 0,8) est écarté, sauf si le tri des bonnets est quasi certain."""
        sure = [b for b in balls if getattr(b, "score", 0) >= ball_thr]
        if not sure:
            return caps
        out = []
        for c in caps:
            on_ball = any(np.hypot(c.u - b.u, c.v - b.v) < 1.5 * max(c.r_px, b.r_px) for b in sure)
            if not on_ball or getattr(c, "score", 0) >= keep_cap:
                out.append(c)
        return out

    MAX_CAND = 1500
    CAP_R_SCALE = 0.75     # R44 : rayon apparent des bonnets mesuré à l'image ≈ 0,75 × rayon calculé
    HALF_RES_MIN_R = 10.0  # R50 : au-delà, recherche des candidats à demi-résolution

    def _caps_v2(self, full, hsv, cap_mask, x0, y0, sorter, hints=None):
        """R44 : candidats bonnets = maxima de la transformée de distance de trois masques larges (clair peu
        saturé, sombre, rouge) dans l'eau, à l'échelle d'une tête ; le tri appris (2e génération) classe.
        Mesuré sur 9 images entières de Q2 GWP–CNM (91 bonnets visibles, étiquetés par Claude, évaluation
        image retirée) : 80 % des bonnets trouvés (ancienne détection couleur : 29 %), équipe juste 9 fois
        sur 10, ~3 fausses détections par image (écartées ensuite par le suivi et l'effectif)."""
        import time as _t
        P = getattr(self, "_prof", None)
        _t0 = _t.perf_counter()
        cfg = self.cfg
        r_mid = getattr(self, "_r_mid", None)
        if r_mid is None:
            try:
                r_mid = float(self.cam.apparent_radius_px([cfg.pool.length / 2, cfg.pool.width / 2, cfg.cap_height_m],
                                                          cfg.cap_radius_m)) * self.CAP_R_SCALE
            except Exception:  # noqa: BLE001
                r_mid = 12.0
            r_mid = r_mid if np.isfinite(r_mid) and 2 < r_mid < 200 else 12.0
            self._r_mid = r_mid
        # R50 : têtes assez grosses (rayon médian >= HALF_RES_MIN_R px) : recherche des candidats sur l'image
        # réduite de moitié (4 fois moins de pixels), positions et épaisseurs ramenées en pleine résolution ; le
        # tri appris et les vignettes de numéros restent en pleine résolution
        sc = 2 if (r_mid >= self.HALF_RES_MIN_R and os.getenv("AQUAMETRIC_DEMI_RESOLUTION", "0") == "1") else 1
        hsv_s, cm_s = hsv, cap_mask
        if not hasattr(self, "_k2"):
            self._k2 = np.ones((2, 2), np.uint8)
        if sc > 1:
            hh, ww = hsv.shape[:2]
            hsv_s = cv2.resize(hsv, (ww // sc, hh // sc), interpolation=cv2.INTER_NEAREST)
            cm_s = cv2.resize(cap_mask, (ww // sc, hh // sc), interpolation=cv2.INTER_NEAREST)
        if hints is not None:
            # R50 : image légère : seulement autour des joueuses suivies (disques de 4 rayons, 40 px au moins :
            # une joueuse bouge de 0,4 m au plus en 0,2 s)
            loc = np.zeros(cm_s.shape[:2], np.uint8)
            for hu, hv, hr in hints:
                cv2.circle(loc, (int((hu - x0) / sc), int((hv - y0) / sc)), int(max(40.0, 4.0 * hr) / sc), 255, -1)
            cm_s = cm_s & loc
        h, s_, v = cv2.split(hsv_s)
        masks = (((s_ < 75) & (v > 95)), ((v < 115) & (s_ < 110)), (((h < 8) | (h > 165)) & (s_ > 90) & (v > 70)))
        rm = r_mid / sc
        k = int(max(5 if sc == 1 else 3, rm)) | 1
        ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        L, W = cfg.pool.length, cfg.pool.width
        # R50 : calculs vectorisés (2000 pics par image : la boucle Python coûtait 200 ms, le dédoublonnage
        # par paires 300 ms sur le PC de l'utilisatrice). Mêmes règles qu'avant.
        P_d, P_u, P_v = [], [], []
        for m in masks:
            m = m.astype(np.uint8) * 255
            m = cv2.morphologyEx(m, cv2.MORPH_OPEN, self.kernel if sc == 1 else self._k2)
            m = m & cm_s
            if not cv2.countNonZero(m):
                continue
            d = cv2.distanceTransform(m, cv2.DIST_L2, 3)
            mx = cv2.dilate(d, ker)
            ys, xs = np.where((d >= mx - 1e-6) & (d > 0.25 * rm))
            if len(ys):
                P_d.append(d[ys, xs].astype(float) * sc)
                P_u.append(xs.astype(float) * sc + (sc - 1) / 2 + x0)
                P_v.append(ys.astype(float) * sc + (sc - 1) / 2 + y0)
        _t1 = _t.perf_counter()
        if not P_d:
            return []
        dd_a, u_a, v_a = np.concatenate(P_d), np.concatenate(P_u), np.concatenate(P_v)
        n_peaks = len(dd_a)
        with np.errstate(all="ignore"):
            X_a = self.cam.backproject_to_height(np.c_[u_a, v_a], cfg.cap_height_m)
            r_a = self.cam.apparent_radius_px(X_a, cfg.cap_radius_m) * self.CAP_R_SCALE
            ok = (np.all(np.isfinite(X_a), 1) & (X_a[:, 0] >= -0.5) & (X_a[:, 0] <= L + 0.5) & (X_a[:, 1] >= 0.0)
                  & (X_a[:, 1] <= W + 0.3) & np.isfinite(r_a) & (r_a > 2) & (r_a <= 150)
                  & (dd_a >= 0.3 * r_a) & (dd_a <= 2.2 * r_a))
        idx = np.where(ok)[0]
        idx = idx[np.argsort(-dd_a[idx], kind="stable")]
        cand = []
        if len(idx):
            # dédoublonnage glouton (le plus épais d'abord) par grille : un pic est gardé s'il n'y a aucun pic
            # gardé à moins de 0,9 de SON rayon
            g = float(max(1.0, 0.9 * r_a[idx].max()))
            grid = {}
            for i in idx:
                u, vv, r = u_a[i], v_a[i], r_a[i]
                cx, cy = int(u // g), int(vv // g)
                lim = (0.9 * r) ** 2
                hit = False
                for gx in (cx - 1, cx, cx + 1):
                    for gy in (cy - 1, cy, cy + 1):
                        for (uu, vq) in grid.get((gx, gy), ()):
                            if (u - uu) ** 2 + (vv - vq) ** 2 <= lim:
                                hit = True
                                break
                        if hit:
                            break
                    if hit:
                        break
                if hit:
                    continue
                grid.setdefault((cx, cy), []).append((u, vv))
                cand.append(Detection("?", float(u), float(vv), float(r), float(dd_a[i] / r), X_a[i].copy()))
        if not cand:
            return []
        # mémoire bornée (PC de l'utilisateur : « Could not allocate memory » avec plusieurs fils de détection) :
        # classement par paquets de 96 (mémoire bornée par fil) ; au-delà de MAX_CAND, les plus « ronds » seulement
        if len(cand) > self.MAX_CAND:
            cand = sorted(cand, key=lambda c: abs(np.log(max(c.score, 1e-3) / 0.7)))
            cand = cand[:self.MAX_CAND]
        _t2 = _t.perf_counter()
        res = []
        for i in range(0, len(cand), 96):
            res += sorter.classify(full, cand[i:i + 96])
        if P is not None:
            _t3 = _t.perf_counter()
            for k_, v_ in (("pics", _t1 - _t0), ("dedoublonnage", _t2 - _t1), ("tri_appris", _t3 - _t2),
                           ("n_pics", n_peaks), ("n_candidats", len(cand))):
                P[k_] = P.get(k_, 0.0) + v_
        keep = [replace(d, cls=c, score=p) for d, (c, p) in zip(cand, res) if c is not None]
        out = []
        for d in sorted(keep, key=lambda d: -d.score):          # une tête = une détection, toutes équipes
            # R46 : 3 rayons (1,6 laissait 2 à 4 cercles sur une même tête, vu sur les réponses de l'utilisatrice ;
            # 3 plutôt que 2,5 : moins de cercles sur le bras ou le maillot voisin, même rappel à 1 point près)
            if all(np.hypot(d.u - o.u, d.v - o.v) >= 3.0 * max(d.r_px, o.r_px) for o in out):
                out.append(d)
        gk = [d for d in out if d.cls == "GK"][:2]
        return [d for d in out if d.cls != "GK"] + gk

    def filter_static(self, balls, trust=None):
        """Écarte les objets jaunes immobiles. État temporel : à appeler dans l'ordre des images.
        trust : note au-delà de laquelle le tri appris a reconnu le ballon (tenu immobile par une joueuse)."""
        self.static_map *= 0.995
        keep = []
        for d in balls:
            ij = self._static_ij(d)
            if ij is None:
                keep.append(d)
                continue
            i, j = ij
            blk = self.static_map[max(0, i - 1):i + 2, max(0, j - 1):j + 2]
            if blk.max() < 110 or (trust is not None and d.score >= trust):
                keep.append(d)
            self.static_map[i, j] += 1.0
        return keep[:5]

    def _detect_yolo(self, frame, hsv):  # pragma: no cover - dépend d'un modèle externe
        res = self.yolo(frame, verbose=False, classes=[0])[0]
        return self._yolo_boxes_to_detections(res.boxes.xyxy.cpu().numpy(), hsv)

    def _yolo_boxes_to_detections(self, boxes, hsv):
        """Boîtes « personne » du réseau -> bonnets. Mêmes garde-fous géométriques que la détection couleur
        (P1-193) : point devant la caméra (une boîte au-dessus de l'horizon du plan des bonnets se rétroprojette
        DERRIÈRE la caméra mobile), dans le bassin (pas le public ni les bancs), gardiens dans leur zone."""
        cfg = self.cfg
        H, W = hsv.shape[:2]
        out = []
        for b in boxes:
            x1, y1, x2, y2 = (int(round(float(c))) for c in b[:4])
            x1, x2 = max(0, min(W, x1)), max(0, min(W, x2))
            y1, y2 = max(0, min(H, y1)), max(0, min(H, y2))
            if x2 <= x1 or y2 <= y1:
                continue
            hh = max(4, (y2 - y1) // 3)
            crop = hsv[y1:y1 + hh, x1:x2]
            if crop.size == 0:
                continue
            votes = {k: int(color_mask(crop, c).sum() // 255) for k, c in
                     (("A", cfg.team_a.cap), ("B", cfg.team_b.cap), ("GK", cfg.goalkeeper_cap))}
            cls = max(votes, key=votes.get)
            if votes[cls] < 6:
                continue
            u, v = (x1 + x2) / 2, y1 + min(hh, y2 - y1) / 2
            X = self.cam.backproject_to_height([u, v], cfg.cap_height_m)
            if not np.all(np.isfinite(X)) or not _in_front(self.cam, X):
                continue
            if not (-1.0 <= X[0] <= cfg.pool.length + 1.0 and -1.0 <= X[1] <= cfg.pool.width + 1.0):
                continue
            if cls == "GK" and not in_goalkeeper_zone(X, cfg.pool):
                continue
            out.append(Detection(cls, u, v, (x2 - x1) / 4, 1.0, X))
        return out


def _is_white(ranges) -> bool:
    """Couleur peu saturée (blanc, gris) : sujette aux reflets de l'eau."""
    try:
        return bool(ranges) and all(float(r[4]) <= 80 for r in ranges)
    except (TypeError, IndexError, ValueError):
        return False


def same_team_nms(dets, factor=1.6):
    """Deux détections d'une même équipe collées (bonnet + épaule, bonnet coupé par un chiffre) : une seule
    joueuse. On garde la mieux notée."""
    keep = []
    for d in sorted(dets, key=lambda d: -d.score):
        if all(np.hypot(d.u - k.u, d.v - k.v) > factor * max(d.r_px, k.r_px, 3.0) for k in keep):
            keep.append(d)
    return keep


def suppress_cap_numbers(dets, other, factor=1.3):
    """Un bonnet d'une couleur dont le centre tombe dans un bonnet de l'autre couleur est le numéro
    (chiffres blancs sur bonnet foncé, ou l'inverse) : on garde le plus grand des deux disques."""
    keep = []
    for d in dets:
        clash = [o for o in other if np.hypot(d.u - o.u, d.v - o.v) <= factor * max(o.r_px, d.r_px, 3.0)]
        if not any(o.r_px >= d.r_px for o in clash):
            keep.append(d)
    return keep


def in_goalkeeper_zone(X, pool, depth_m=7.0, half_width_m=5.5):
    """Bonnet rouge plausible pour une gardienne : devant un but (et pas une bouée rouge de la ligne d'eau)."""
    if X is None or not np.all(np.isfinite(X)):
        return False
    near_goal = min(X[0], pool.length - X[0]) <= depth_m
    return bool(near_goal and abs(X[1] - pool.width / 2) <= half_width_m)


def merge_detections(color_dets, net_dets, min_px=6.0):
    """Union des détections couleur et réseau : une détection réseau à moins d'un rayon (ou ``min_px``) d'une
    détection couleur de la même équipe est un doublon et n'est pas ajoutée."""
    out = list(color_dets)
    for d in net_dets:
        dup = any(c.cls == d.cls and ((c.u - d.u) ** 2 + (c.v - d.v) ** 2) ** 0.5 <= max(min_px, c.r_px, d.r_px)
                  for c in color_dets)
        if not dup:
            out.append(d)
    return out
