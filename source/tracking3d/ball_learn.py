"""R38 : tri appris du ballon, entraîné sur le match lui-même (aucune annotation à la main).

Le détecteur par couleur propose beaucoup de candidats jaunes (ballon, plots, flotteurs, reflets). L'analyse
complète (filtre monde + trajectoire physique) désigne déjà, image par image, lequel est le ballon. On s'en sert
d'étiquettes : vignette sur le ballon retenu = « ballon », vignette loin de lui = « pas ballon ». Un petit
classifieur (descripteurs de forme et de couleur + régression logistique, en numpy pur) apprend alors à
reconnaître le ballon de CE match, y compris dans les images où les filtres l'avaient écarté.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np

PATCH = 32


def _patch(img, u, v, r):
    s = int(max(8, 2.5 * r))
    x0, y0 = int(u) - s, int(v) - s
    if x0 < 0 or y0 < 0 or x0 + 2 * s > img.shape[1] or y0 + 2 * s > img.shape[0]:
        return None
    return cv2.resize(img[y0:y0 + 2 * s, x0:x0 + 2 * s], (PATCH, PATCH), interpolation=cv2.INTER_AREA)


class _Fixed:
    def __init__(self, cam):
        self.cam = cam

    def camera_at(self, t):
        return self.cam


def export_set(job_dir, video, cfg, out, n=400, cam=None):
    from tracking3d.calib_check import load_track
    from tracking3d.detect import Detector
    from tracking3d.video import open_video
    from tracking3d.world_fit import track_k1, undistort_image
    job_dir = Path(job_dir)
    if cam is not None:
        track, k1 = _Fixed(cam), 0.0
    else:
        track = load_track(json.loads((job_dir / "camera_track.json").read_text(encoding="utf-8")))
        k1 = track_k1(track)
    ball = {}
    with open(job_dir / "ballon.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("u_px") and r.get("v_px"):
                ball[int(r["frame"])] = (float(r["u_px"]), float(r["v_px"]))
    frames = sorted(ball)
    pick = frames[:: max(1, len(frames) // max(1, n))]
    cap = open_video(video)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    X, Y, M = [], [], []
    for fr_i in pick:
        cap.set(cv2.CAP_PROP_POS_FRAMES, fr_i)
        ok, img = cap.read()
        if not ok:
            continue
        img = undistort_image(img, k1)
        det = Detector(track.camera_at(fr_i / fps), cfg)
        _, balls = det.detect_raw(img)
        bu, bv = ball[fr_i]
        for d in balls:
            dist = float(np.hypot(d.u - bu, d.v - bv))
            lab = 1 if dist <= max(6.0, 1.2 * d.r_px) else (0 if dist >= 40.0 else -1)
            pt = _patch(img, d.u, d.v, d.r_px) if lab >= 0 else None
            if pt is None:
                continue
            X.append(pt)
            Y.append(lab)
            M.append([fr_i, d.u, d.v, d.r_px, d.score])
    cap.release()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, X=np.array(X, np.uint8).reshape(-1, PATCH, PATCH, 3), y=np.array(Y, np.int8),
                        meta=np.array(M, np.float32).reshape(-1, 5))
    return {"fichier": str(out), "images": len(pick), "vignettes": len(Y), "ballon": int(sum(Y)),
            "pas_ballon": int(len(Y) - sum(Y))}


def features(patches):
    """Descripteurs d'une vignette 32×32 BGR : histogrammes HSV du centre et de l'anneau, gradients (HOG
    grossier 4×4 cellules × 8 orientations), contraste centre/anneau. Rapide, sans réseau."""
    P = np.asarray(patches, np.uint8).reshape(-1, PATCH, PATCH, 3)
    yy, xx = np.mgrid[:PATCH, :PATCH]
    rr = np.hypot(yy - PATCH / 2 + 0.5, xx - PATCH / 2 + 0.5)
    centre, ring = rr < PATCH * 0.22, (rr > PATCH * 0.3) & (rr < PATCH * 0.48)
    out = []
    for p in P:
        hsv = cv2.cvtColor(p, cv2.COLOR_BGR2HSV)
        f = []
        for m in (centre, ring):
            h = hsv[m]
            f += list(np.histogram(h[:, 0], 12, (0, 180))[0] / max(1, len(h)))
            f += list(np.histogram(h[:, 1], 6, (0, 256))[0] / max(1, len(h)))
            f += list(np.histogram(h[:, 2], 6, (0, 256))[0] / max(1, len(h)))
        g = cv2.cvtColor(p, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
        mag, ang = np.hypot(gx, gy), (np.arctan2(gy, gx) % np.pi)
        b = np.minimum((ang / np.pi * 8).astype(int), 7)
        hog = np.zeros((4, 4, 8), np.float32)
        for cy in range(4):
            for cx in range(4):
                sl = (slice(cy * 8, cy * 8 + 8), slice(cx * 8, cx * 8 + 8))
                hog[cy, cx] = np.bincount(b[sl].ravel(), mag[sl].ravel(), 8)
        hog = hog.ravel()
        f += list(hog / (np.linalg.norm(hog) + 1e-6))
        f += [float(g[centre].mean() - g[ring].mean()) / 255.0, float(hsv[centre][:, 1].mean() - hsv[ring][:, 1].mean()) / 255.0]
        out.append(f)
    return np.array(out, np.float32)


class BallClassifier:
    """Régression logistique L2 (descente de gradient), normalisation intégrée. Sauvegarde en .npz."""

    def __init__(self, w=None, b=0.0, mu=None, sd=None, thr=0.5):
        self.w, self.b, self.mu, self.sd, self.thr = w, b, mu, sd, thr

    def fit(self, F, y, lam=1e-2, iters=600, lr=0.5):
        y = np.asarray(y, np.float32)
        self.mu, self.sd = F.mean(0), F.std(0) + 1e-6
        Z = (F - self.mu) / self.sd
        pos = max(1.0, y.sum())
        wt = np.where(y > 0, len(y) / (2 * pos), len(y) / (2 * max(1.0, len(y) - pos)))   # classes équilibrées
        w, b = np.zeros(Z.shape[1], np.float32), 0.0
        for _ in range(iters):
            p = 1 / (1 + np.exp(-(Z @ w + b)))
            g = (p - y) * wt
            w -= lr * (Z.T @ g / len(y) + lam * w)
            b -= lr * float(g.mean())
        self.w, self.b = w, b
        return self

    def proba(self, F):
        return 1 / (1 + np.exp(-(((F - self.mu) / self.sd) @ self.w + self.b)))

    def save(self, path):
        np.savez(path, w=self.w, b=self.b, mu=self.mu, sd=self.sd, thr=self.thr)

    @classmethod
    def load(cls, path):
        z = np.load(path)
        return cls(z["w"], float(z["b"]), z["mu"], z["sd"], float(z["thr"]))


def cross_validate(F, y, groups, k=4):
    """Validation croisée par blocs d'images (pas de fuite entre vignettes d'une même image)."""
    y = np.asarray(y)
    g = np.asarray(groups)
    ug = np.unique(g)
    fold = {v: i % k for i, v in enumerate(ug)}
    fid = np.array([fold[v] for v in g])
    P = np.zeros(len(y))
    for i in range(k):
        tr, te = fid != i, fid == i
        if te.any() and len(np.unique(y[tr])) == 2:
            P[te] = BallClassifier().fit(F[tr], y[tr]).proba(F[te])
    return P
