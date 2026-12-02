"""Modèle caméra : calibration à partir de points du terrain, projection 3D <-> image.

Une seule image suffit : on clique >= 4 points connus du terrain (coins, intersections
des lignes 2 m / 5 m / 6 m avec les bords, poteaux de but au niveau de l'eau...).
On en déduit l'homographie eau->image, puis la focale et la pose complète (K, R, t),
ce qui permet de reconstruire en 3D (bonnets à Z = 0,2 m, ballon en vol à Z quelconque).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Camera:
    K: np.ndarray
    R: np.ndarray
    t: np.ndarray            # (3,)
    image_size: tuple        # (w, h)
    reproj_error_px: float = float("nan")

    # ------------------------------------------------------------------ io
    def to_dict(self):
        return {"K": self.K.tolist(), "R": self.R.tolist(), "t": self.t.tolist(),
                "image_size": list(self.image_size), "reproj_error_px": self.reproj_error_px}

    @staticmethod
    def from_dict(d):
        return Camera(np.array(d["K"], float), np.array(d["R"], float), np.array(d["t"], float),
                      tuple(d["image_size"]), d.get("reproj_error_px", float("nan")))

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @staticmethod
    def load(path):
        return Camera.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # ------------------------------------------------------------ geometry
    @property
    def center(self):
        return -self.R.T @ self.t

    def project(self, X):
        """X (...,3) en mètres -> pixels (...,2)."""
        X = np.asarray(X, float)
        Xc = X @ self.R.T + self.t
        x = Xc @ self.K.T
        return x[..., :2] / x[..., 2:3]

    def backproject_to_height(self, uv, z):
        """Pixel(s) (...,2) -> point 3D sur le plan horizontal Z = z."""
        uv = np.asarray(uv, float)
        ones = np.ones(uv.shape[:-1] + (1,))
        rays = np.concatenate([uv, ones], -1) @ np.linalg.inv(self.K).T @ self.R  # = R^T K^-1 p
        C = self.center
        s = (z - C[2]) / rays[..., 2]
        return C + s[..., None] * rays

    def ray(self, uv):
        d = np.linalg.inv(self.K) @ np.array([uv[0], uv[1], 1.0])
        d = self.R.T @ d
        return self.center, d / np.linalg.norm(d)

    def apparent_radius_px(self, X, radius_m):
        """Rayon apparent (px) d'une sphère de rayon radius_m centrée en X."""
        X = np.asarray(X, float)
        depth = (X @ self.R.T + self.t)[..., 2]
        return self.K[0, 0] * radius_m / np.maximum(depth, 1e-6)

    def homography_ground_to_image(self, z=0.0):
        """Homographie du plan Z=z (coord. X,Y) vers l'image."""
        M = self.K @ np.column_stack([self.R[:, 0], self.R[:, 1], self.R[:, 2] * z + self.t])
        return M / M[2, 2]


def _focal_from_homography(G, cx, cy):
    """Estimation de la focale (pixels carrés, point principal connu) à partir de H plan->image."""
    T = np.array([[1, 0, -cx], [0, 1, -cy], [0, 0, 1.0]])
    g = T @ G
    g1, g2 = g[:, 0], g[:, 1]
    cands = []
    den = g1[2] * g2[2]
    if abs(den) > 1e-12:
        f2 = -(g1[0] * g2[0] + g1[1] * g2[1]) / den
        if f2 > 0:
            cands.append(f2)
    den = g1[2] ** 2 - g2[2] ** 2
    if abs(den) > 1e-12:
        f2 = -((g1[0] ** 2 + g1[1] ** 2) - (g2[0] ** 2 + g2[1] ** 2)) / den
        if f2 > 0:
            cands.append(f2)
    if not cands:
        return None
    return float(np.sqrt(np.median(cands)))


def calibrate_from_points(image_pts, pool_pts, image_size, focal_px=None):
    """image_pts (N,2) pixels ; pool_pts (N,2) ou (N,3) mètres (Z=0 si absent). N >= 4.

    Retourne une Camera. Si focal_px n'est pas fourni il est estimé ; avec >= 6 points
    non alignés il est affiné en minimisant l'erreur de reprojection.
    """
    image_pts = np.asarray(image_pts, np.float64)
    P = np.asarray(pool_pts, np.float64)
    if P.shape[1] == 2:
        P = np.column_stack([P, np.zeros(len(P))])
    w, h = image_size
    cx, cy = w / 2.0, h / 2.0
    if len(P) < 4:
        raise RuntimeError("Il faut au moins 4 points de calibration.")
    sv = np.linalg.svd(P[:, :2] - P[:, :2].mean(0), compute_uv=False)
    if sv[1] < 0.05 * sv[0] or sv[1] < 1.0:
        raise RuntimeError("Points de calibration presque alignés : cliquer aussi des points "
                           "sur l'autre bord (proche ET opposé) du terrain.")
    planar = np.allclose(P[:, 2], 0)

    def solve(f):
        K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])
        flag = cv2.SOLVEPNP_IPPE if (planar and len(P) >= 4) else cv2.SOLVEPNP_ITERATIVE
        ok, rvec, tvec = cv2.solvePnP(P, image_pts, K, None, flags=flag)
        if not ok:
            return None
        rvec, tvec = cv2.solvePnPRefineLM(P, image_pts, K, None, rvec, tvec)
        proj, _ = cv2.projectPoints(P, rvec, tvec, K, None)
        err = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - image_pts) ** 2, 1))))
        R, _ = cv2.Rodrigues(rvec)
        return Camera(K, R, tvec.ravel(), (w, h), err)

    if focal_px is None:
        if planar:
            G, _ = cv2.findHomography(P[:, :2], image_pts, 0)
            focal_px = _focal_from_homography(G, cx, cy)
        if focal_px is None or not (0.3 * w < focal_px < 8 * w):
            focal_px = 1.2 * w
        if len(P) >= 6:
            fs = focal_px * np.exp(np.linspace(-0.7, 0.7, 57))
            best = min((c for c in (solve(f) for f in fs) if c is not None and c.center[2] > 0),
                       key=lambda c: c.reproj_error_px, default=None)
            if best is not None:
                return _check(best)
    cam = solve(focal_px)
    if cam is None:
        raise RuntimeError("Calibration impossible : vérifier les points cliqués.")
    return _check(cam)


def _check(cam):
    if cam.center[2] <= 0:
        raise RuntimeError(
            "La caméra se retrouve sous l'eau : le repère est probablement inversé. "
            "Origine = coin proche à GAUCHE de l'image, X vers la droite, Y vers le bord opposé.")
    return cam


class CameraMotionTracker:
    """EXPÉRIMENTAL : suit une caméra qui panoramique / zoome, en recalant chaque image sur
    l'image de calibration par points ORB (décor statique), puis en refaisant solvePnP."""

    def __init__(self, ref_frame, cam: Camera, calib_img_pts, calib_pool_pts, mask=None):
        self.orb = cv2.ORB_create(3000)
        self.ref_gray = cv2.cvtColor(ref_frame, cv2.COLOR_BGR2GRAY)
        self.kp_ref, self.des_ref = self.orb.detectAndCompute(self.ref_gray, mask)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.cam_ref = cam
        self.img_pts = np.asarray(calib_img_pts, np.float64)
        self.pool_pts = np.asarray(calib_pool_pts, np.float64)
        self.last = cam

    def update(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        kp, des = self.orb.detectAndCompute(gray, None)
        if des is None or self.des_ref is None:
            return self.last
        m = self.matcher.match(self.des_ref, des)
        if len(m) < 30:
            return self.last
        src = np.float32([self.kp_ref[x.queryIdx].pt for x in m])
        dst = np.float32([kp[x.trainIdx].pt for x in m])
        M, inl = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
        if M is None or inl.sum() < 25:
            return self.last
        pts = cv2.perspectiveTransform(self.img_pts.reshape(-1, 1, 2), M).reshape(-1, 2)
        try:
            self.last = calibrate_from_points(pts, self.pool_pts, self.cam_ref.image_size,
                                              focal_px=None if len(pts) >= 6 else self.cam_ref.K[0, 0])
        except RuntimeError:
            pass
        return self.last
