"""Détection des bonnets (3 classes : équipe A, équipe B, gardiennes) et du ballon.

Méthode par défaut : segmentation couleur HSV + filtre de taille géométrique (le rayon
observé doit correspondre au rayon attendu d'un bonnet à cet endroit de la piscine,
calculé par le modèle caméra). Cela élimine la majorité des reflets et de l'écume.

Option : si `ultralytics` est installé et un modèle YOLO fourni, les détections de
personnes servent de candidats et la couleur du haut de la boîte décide de la classe.
"""
from __future__ import annotations

from dataclasses import dataclass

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


def _safe_pixels(cam: Camera, X, keep_behind=False):
    """Projection robuste quand la caméra tourne : points derrière la caméra retirés, pixels bornés
    (évite les polygones NaN / géants qui font planter OpenCV sur une caméra mobile)."""
    X = np.asarray(X, float).reshape(-1, 3)
    depth = (X @ cam.R.T + cam.t)[:, 2]
    ok = np.isfinite(depth) & (depth > 0.1)
    if not ok.any():
        return np.zeros((0, 2), np.int32)
    P = cam.project(X[ok])
    w, h = cam.image_size
    lim = 4 * max(w, h)
    P = P[np.all(np.isfinite(P), axis=1)]
    return np.clip(P, -lim, lim).astype(np.int32)


def _edges(corners, n=24):
    c = np.asarray(corners, float)
    return np.concatenate([np.linspace(c[i], c[(i + 1) % len(c)], n, endpoint=False) for i in range(len(c))])


def field_masks(cam: Camera, cfg: Config):
    """Masque du plan d'eau (+1 m de marge) et masque 'volume' (jusqu'à 5 m de haut) pour le ballon."""
    w, h = cam.image_size
    L, W = cfg.pool.length, cfg.pool.width
    m = 1.0
    ground = np.array([[-m, -m, 0], [L + m, -m, 0], [L + m, W + m, 0], [-m, W + m, 0]])
    water = np.zeros((h, w), np.uint8)
    vol = np.zeros((h, w), np.uint8)
    pts = _safe_pixels(cam, _edges(ground))
    if len(pts) >= 3:
        cv2.fillPoly(water, [cv2.convexHull(pts)], 255)
    box = np.concatenate([_edges(ground), _edges(ground + [0, 0, 5.0])])
    pts = _safe_pixels(cam, box)
    if len(pts) >= 3:
        cv2.fillPoly(vol, [cv2.convexHull(pts)], 255)
    return water, vol


def goal_mask(cam: Camera, cfg: Config, margin_m=0.25):
    """Zone des cadres de but (blancs) à ignorer pour les bonnets blancs/bleus."""
    w, h = cam.image_size
    L, W, gw, gh = cfg.pool.length, cfg.pool.width, cfg.pool.goal_width, cfg.pool.goal_height
    m = np.zeros((h, w), np.uint8)
    for gx in (0.0, L):
        frame = [[gx, W / 2 - gw / 2, 0], [gx, W / 2 - gw / 2, gh], [gx, W / 2 + gw / 2, gh], [gx, W / 2 + gw / 2, 0]]
        P = _safe_pixels(cam, frame)
        if len(P) < 2:
            continue                       # but hors champ / derrière la caméra
        r = cam.apparent_radius_px(np.array(frame[1], float), margin_m)
        r = int(np.clip(r if np.isfinite(r) else 3, 3, 100))
        cv2.polylines(m, [P], False, 255, 2 * r)
    return m


class Detector:
    def __init__(self, cam: Camera, cfg: Config, yolo_model: str | None = None):
        self.cam, self.cfg = cam, cfg
        self.water_mask, self.volume_mask = field_masks(cam, cfg)
        self.cap_mask = cv2.bitwise_and(self.water_mask, cv2.bitwise_not(goal_mask(cam, cfg)))
        # carte des objets jaunes immobiles (plots, publicités) pour ne pas les prendre pour le ballon
        self.static_cell = 6
        self.static_map = np.zeros((cam.image_size[1] // 6 + 1, cam.image_size[0] // 6 + 1), np.float32)
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        # fermeture adaptée à la taille des bonnets : bouche les chiffres sans souder deux bonnets voisins
        r_mid = float(cam.apparent_radius_px([cfg.pool.length / 2, cfg.pool.width / 2, cfg.cap_height_m],
                                             cfg.cap_radius_m))
        k = int(round(0.7 * r_mid)) | 1
        self.close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)) if k >= 5 else None
        self.yolo = None
        if yolo_model:
            try:
                from ultralytics import YOLO  # type: ignore
                self.yolo = YOLO(yolo_model)
            except Exception as e:  # pragma: no cover
                print(f"[detect] YOLO indisponible ({e}) -> détection couleur seule")

    def set_camera(self, cam: Camera):
        self.cam = cam
        self.water_mask, self.volume_mask = field_masks(cam, self.cfg)
        self.cap_mask = cv2.bitwise_and(self.water_mask, cv2.bitwise_not(goal_mask(cam, self.cfg)))

    def warmup(self, frames):
        """Repère les objets jaunes fixes (plots, pubs) sur un échantillon d'images réparties
        dans la vidéo : présents à la même place sur > 40 % des images -> jamais le ballon."""
        cnt = np.zeros_like(self.static_map)
        for fr in frames:
            hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)
            m = color_mask(hsv, self.cfg.ball) & self.volume_mask
            hit = np.zeros_like(cnt, bool)
            for d in self._blobs(m, "ball", self.cfg.hand_height_m, self.cfg.ball_radius_m, 30):
                hit[int(d.v) // self.static_cell, int(d.u) // self.static_cell] = True
            cnt += hit
        if len(frames):
            perm = cnt > 0.4 * len(frames)
            self.static_map[perm] = 1e6
        return int(perm.sum()) if len(frames) else 0

    # ----------------------------------------------------------------------------
    def _blobs(self, mask, cls, z, radius_m, max_n):
        cfg = self.cfg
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
            bw, bh = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
            r_obs = np.sqrt(area / np.pi)
            X = self.cam.backproject_to_height([u, v], z)
            if not np.all(np.isfinite(X)):
                continue
            r_exp = float(self.cam.apparent_radius_px(X, radius_m))
            ratio = r_obs / max(r_exp, 1e-3)
            fill = area / float(bw * bh)
            aspect = min(bw, bh) / max(bw, bh)
            if cls == "ball":
                # le ballon en l'air est plus proche de la caméra -> peut paraître plus gros
                ok = lo * 0.8 < ratio < hi * 1.6
            else:
                ok = lo < ratio < hi
            if not ok or aspect < 0.35 or fill < 0.35:
                continue
            score = aspect * min(fill / 0.785, 1.0) * np.exp(-abs(np.log(ratio)))
            out.append(Detection(cls, float(u), float(v), float(r_obs), float(score), X))
        out.sort(key=lambda d: -d.score)
        return out[:max_n]

    def detect(self, frame):
        cfg = self.cfg
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        dets = []
        mA = color_mask(hsv, cfg.team_a.cap) & self.cap_mask
        mB = color_mask(hsv, cfg.team_b.cap) & self.cap_mask
        mG = color_mask(hsv, cfg.goalkeeper_cap) & self.water_mask
        dA = self._blobs(mA, "A", cfg.cap_height_m, cfg.cap_radius_m, 12)
        dB = self._blobs(mB, "B", cfg.cap_height_m, cfg.cap_radius_m, 12)
        dets += suppress_cap_numbers(dA, dB) + suppress_cap_numbers(dB, dA)
        dets += [d for d in self._blobs(mG, "GK", cfg.cap_height_m, cfg.cap_radius_m, 6) if in_goalkeeper_zone(d.X, cfg.pool)][:4]
        if self.yolo is not None:
            # Fusion : le réseau retrouve des joueuses dont le bonnet est mal segmenté (reflets, contre-jour) ;
            # la couleur garde celles que le réseau rate (têtes seules hors de l'eau). Doublons fusionnés.
            dets = merge_detections(dets, self._detect_yolo(frame, hsv))
        mBall = color_mask(hsv, cfg.ball) & self.volume_mask
        balls = self._blobs(mBall, "ball", cfg.hand_height_m, cfg.ball_radius_m, 8)
        self.static_map *= 0.995
        keep = []
        for d in balls:
            i, j = int(d.v) // self.static_cell, int(d.u) // self.static_cell
            blk = self.static_map[max(0, i - 1):i + 2, max(0, j - 1):j + 2]
            if blk.max() < 110:
                keep.append(d)
            self.static_map[i, j] += 1.0
        dets += keep[:5]
        return dets

    def _detect_yolo(self, frame, hsv):  # pragma: no cover - dépend d'un modèle externe
        cfg = self.cfg
        res = self.yolo(frame, verbose=False, classes=[0])[0]
        out = []
        for b in res.boxes.xyxy.cpu().numpy():
            x1, y1, x2, y2 = b.astype(int)
            hh = max(4, (y2 - y1) // 3)
            crop = hsv[y1:y1 + hh, x1:x2]
            if crop.size == 0:
                continue
            votes = {k: int(color_mask(crop, c).sum() // 255) for k, c in
                     (("A", cfg.team_a.cap), ("B", cfg.team_b.cap), ("GK", cfg.goalkeeper_cap))}
            cls = max(votes, key=votes.get)
            if votes[cls] < 6:
                continue
            u, v = (x1 + x2) / 2, y1 + hh / 2
            X = self.cam.backproject_to_height([u, v], cfg.cap_height_m)
            out.append(Detection(cls, u, v, (x2 - x1) / 4, 1.0, X))
        return out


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
