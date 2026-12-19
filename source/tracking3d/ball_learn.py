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


def ball_radius(cam, cfg, d):
    """Rayon apparent du ballon (px) à l'endroit du candidat : la vignette est cadrée sur le ballon entier, même
    quand le candidat n'est qu'un panneau coloré (ballon multicolore)."""
    try:
        r = 0.7 * float(cam.apparent_radius_px(d.X, cfg.ball_radius_m))
        if np.isfinite(r) and r > 1:
            return max(r, float(d.r_px))
    except Exception:  # noqa: BLE001
        pass
    return float(d.r_px)


def _patch(img, u, v, r):
    """Vignette centrée sur (u, v). Près du bord de l'image, la partie manquante est complétée en miroir (avant :
    pas de vignette, et le candidat recevait une note neutre de 0,5 qui le faisait gagner — vu sur les avis)."""
    if not (np.isfinite(u) and np.isfinite(v) and np.isfinite(r)):
        return None
    s = int(max(8, 2.5 * r))
    x0, y0 = int(u) - s, int(v) - s
    H, W = img.shape[:2]
    if x0 + 2 * s <= 0 or y0 + 2 * s <= 0 or x0 >= W or y0 >= H:
        return None
    if x0 < 0 or y0 < 0 or x0 + 2 * s > W or y0 + 2 * s > H:
        crop = img[max(0, y0):min(H, y0 + 2 * s), max(0, x0):min(W, x0 + 2 * s)]
        crop = cv2.copyMakeBorder(crop, max(0, -y0), max(0, y0 + 2 * s - H), max(0, -x0), max(0, x0 + 2 * s - W),
                                  cv2.BORDER_REFLECT_101 if min(crop.shape[:2]) > 1 else cv2.BORDER_REPLICATE)
    else:
        crop = img[y0:y0 + 2 * s, x0:x0 + 2 * s]
    return cv2.resize(crop, (PATCH, PATCH), interpolation=cv2.INTER_AREA)


class _Fixed:
    def __init__(self, cam):
        self.cam = cam

    def camera_at(self, t):
        return self.cam


def job_context(job_dir, cfg, cam=None):
    """Caméra (par instant), distorsion et configuration dans le repère de l'analyse (x = 0 sur la ligne de but)."""
    from tracking3d.calib_check import load_track
    from tracking3d.world_fit import track_k1
    job_dir = Path(job_dir)
    if cam is not None:
        return _Fixed(cam), 0.0, cfg
    import dataclasses
    from tracking3d.world_fit import GoalFrameTrack, goal_lines
    track = load_track(json.loads((job_dir / "camera_track.json").read_text(encoding="utf-8")))
    k1 = track_k1(track)
    g0, g1 = goal_lines(track, cfg.pool.length)
    if (g0, g1) != (0.0, float(cfg.pool.length)) and 15.0 < g1 - g0 <= cfg.pool.length:
        track = GoalFrameTrack(track, g0)
        cfg.pool = dataclasses.replace(cfg.pool, length=round(g1 - g0, 2))
    return track, k1, cfg


def export_set(job_dir, video, cfg, out, n=400, cam=None):
    from tracking3d.calib_check import load_track
    from tracking3d.detect import Detector
    from tracking3d.video import open_video
    from tracking3d.world_fit import track_k1, undistort_image
    job_dir = Path(job_dir)
    if cam is not None:
        track, k1 = _Fixed(cam), 0.0
    else:
        import dataclasses
        from tracking3d.world_fit import GoalFrameTrack, goal_lines
        track = load_track(json.loads((job_dir / "camera_track.json").read_text(encoding="utf-8")))
        k1 = track_k1(track)
        # même repère que l'analyse : x = 0 sur la ligne de but (ballon.csv est en mètres terrain)
        g0, g1 = goal_lines(track, cfg.pool.length)
        if (g0, g1) != (0.0, float(cfg.pool.length)) and 15.0 < g1 - g0 <= cfg.pool.length:
            track = GoalFrameTrack(track, g0)
            cfg.pool = dataclasses.replace(cfg.pool, length=round(g1 - g0, 2))
    ball = {}
    res = job_dir / "resultats" if (job_dir / "resultats" / "ballon.csv").exists() else job_dir
    with open(res / "ballon.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("x_m") and r.get("y_m"):
                ball[int(r["frame"])] = (float(r["x_m"]), float(r["y_m"]))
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
        bx, by = ball[fr_i]
        for d in balls:
            if not np.all(np.isfinite(d.X)):
                continue
            # étiquette par la position en mètres (ballon.csv est en coordonnées terrain, l'image de
            # l'analyse peut être une caméra virtuelle stabilisée : les pixels ne se comparent pas)
            dist = float(np.hypot(d.X[0] - bx, d.X[1] - by))
            lab = 1 if dist <= 0.8 else (0 if dist >= 3.0 else -1)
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


_GEOM = None


def _geom():
    global _GEOM
    if _GEOM is None:
        yy, xx = np.mgrid[:PATCH, :PATCH]
        rr = np.hypot(yy - PATCH / 2 + 0.5, xx - PATCH / 2 + 0.5)
        _GEOM = (rr < PATCH * 0.22, (rr > PATCH * 0.3) & (rr < PATCH * 0.48))
    return _GEOM


def _hist(vals, bins, hi):
    """Histogrammes normalisés ligne par ligne (vals : n × k entiers)."""
    idx = np.minimum((vals.astype(np.int32) * bins) // hi, bins - 1)
    n = len(vals)
    # R50 : bincount (np.add.at était ~10 fois plus lent : la moitié du temps du tri des bonnets) ; même résultat
    flat = (np.arange(n, dtype=np.int64)[:, None] * bins + idx).ravel()
    out = np.bincount(flat, minlength=n * bins).reshape(n, bins).astype(np.float32)
    return out / vals.shape[1]


def features(patches):
    """Descripteurs d'une vignette 32×32 BGR : histogrammes HSV du centre et de l'anneau, gradients (HOG
    grossier 4×4 cellules × 8 orientations), contraste centre/anneau. Vectorisé sur toutes les vignettes."""
    P = np.asarray(patches, np.uint8).reshape(-1, PATCH, PATCH, 3)
    n = len(P)
    if n == 0:
        return np.zeros((0, 2 * 24 + 128 + 12 + 2), np.float32)
    centre, ring = _geom()
    hsv = cv2.cvtColor(P.reshape(n * PATCH, PATCH, 3), cv2.COLOR_BGR2HSV).reshape(n, PATCH, PATCH, 3)
    parts = []
    for m in (centre, ring):
        h = hsv[:, m]                                   # n × k × 3
        parts += [_hist(h[..., 0], 12, 180), _hist(h[..., 1], 6, 256), _hist(h[..., 2], 6, 256)]
    g = cv2.cvtColor(P.reshape(n * PATCH, PATCH, 3), cv2.COLOR_BGR2GRAY).astype(np.float32).reshape(n, PATCH, PATCH)
    # Sobel 3×3 vignette par vignette (bord en miroir, comme cv2.Sobel), vectorisé
    q = np.pad(g, ((0, 0), (1, 1), (1, 1)), mode="reflect")
    dx = q[:, :, 2:] - q[:, :, :-2]
    dy = q[:, 2:, :] - q[:, :-2, :]
    gx = dx[:, :-2] + 2 * dx[:, 1:-1] + dx[:, 2:]
    gy = dy[:, :, :-2] + 2 * dy[:, :, 1:-1] + dy[:, :, 2:]
    mag, ang = np.hypot(gx, gy), np.arctan2(gy, gx) % np.pi
    b = np.minimum((ang / np.pi * 8).astype(np.int32), 7)
    cell = (np.arange(PATCH) // 8)
    cid = (cell[:, None] * 4 + cell[None, :])           # 32 × 32 -> 0..15
    flat = (np.arange(n)[:, None, None] * 128 + cid[None] * 8 + b).ravel()
    hog = np.bincount(flat, mag.ravel(), n * 128).reshape(n, 128).astype(np.float32)
    hog /= (np.linalg.norm(hog, axis=1, keepdims=True) + 1e-6)
    parts.append(hog)
    # proportions de couleurs franches (centre / anneau) : rouge-rose, blanc, bleu, eau, peau, jaune — un ballon
    # tricolore = rouge + blanc + bleu ensemble ; un bonnet rouge = rouge seul ; un visage = peau
    H_, S_, V_ = hsv[..., 0].astype(np.int16), hsv[..., 1].astype(np.int16), hsv[..., 2].astype(np.int16)
    cols = [((H_ >= 155) | (H_ <= 6)) & (S_ >= 60) & (V_ >= 70),
            (S_ < 45) & (V_ >= 150),
            (H_ >= 100) & (H_ <= 140) & (S_ >= 50) & (V_ >= 40),
            (H_ >= 65) & (H_ <= 99) & (S_ >= 50),
            (H_ >= 5) & (H_ <= 20) & (S_ >= 40) & (S_ < 170) & (V_ >= 90),
            (H_ >= 21) & (H_ <= 35) & (S_ >= 100)]
    for m in (centre, ring):
        parts.append(np.stack([c[:, m].mean(1) for c in cols], 1).astype(np.float32))
    parts.append(np.stack([(g[:, centre].mean(1) - g[:, ring].mean(1)) / 255.0,
                           (hsv[:, centre][..., 1].mean(1) - hsv[:, ring][..., 1].mean(1)) / 255.0], 1))
    return np.concatenate(parts, 1).astype(np.float32)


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


def train(sets, rounds=2, hi=0.8, lo=0.3, manual=None, manual_weight=5):
    """Entraîne sur des jeux exportés, avec auto-correction des étiquettes : le suivi du ballon se trompe
    parfois de cible (vu sur GWP–CNM : beaucoup de vignettes « pas ballon » montraient en fait le ballon tenu
    par une joueuse). Après un premier passage, les vignettes « pas ballon » jugées ballon avec certitude
    (> hi, en validation croisée) deviennent « ballon », celles entre lo et hi sont mises de côté."""
    Xs, ys, gs = [], [], []
    for k, s in enumerate(sets or []):
        z = np.load(s)
        Xs.append(z["X"]); ys.append(z["y"]); gs.append(k * 1_000_000 + z["meta"][:, 0])
    fixed = [np.zeros(len(v), bool) for v in ys]
    if manual is not None and len(manual[1]):
        # avis donnés à la main (page « Vérifier le ballon ») : jamais corrigés, comptés plusieurs fois
        mX, my = manual
        for r in range(manual_weight):
            Xs.append(mX); ys.append(np.asarray(my)); gs.append(np.full(len(my), -1 - r, float) - 1e7)
            fixed.append(np.ones(len(my), bool))
    X, y, g = np.concatenate(Xs), np.concatenate(ys).astype(int), np.concatenate(gs)
    fixed = np.concatenate(fixed)
    # le ballon est rond : ses vignettes tournées / retournées sont encore des ballons (5 copies de plus des
    # vignettes « ballon » ; même groupe d'image pour la validation croisée)
    pos = np.where(y == 1)[0]
    if len(pos):
        P = X[pos]
        aug = [np.flip(P, 2), np.rot90(P, 1, (1, 2)), np.rot90(P, 2, (1, 2)), np.rot90(P, 3, (1, 2)),
               np.flip(np.rot90(P, 1, (1, 2)), 2)]
        X = np.concatenate([X] + [np.ascontiguousarray(a) for a in aug])
        y = np.concatenate([y] + [y[pos]] * len(aug))
        g = np.concatenate([g] + [g[pos]] * len(aug))
        fixed = np.concatenate([fixed] + [fixed[pos]] * len(aug))
    F = features(X)
    keep = np.ones(len(y), bool)
    for _ in range(rounds):
        P = cross_validate(F[keep], y[keep], g[keep], k=5)
        yk = y[keep].copy()
        fk = fixed[keep]
        flip = (yk == 0) & (P > hi) & ~fk
        unsure = (yk == 0) & (P > lo) & (P <= hi) & ~fk
        yk[flip] = 1
        idx = np.where(keep)[0]
        y[idx] = yk
        keep[idx[unsure]] = False
    clf = BallClassifier().fit(F[keep], y[keep])
    return clf, {"vignettes": int(keep.sum()), "ballon": int(y[keep].sum())}


class Sorter:
    """Tri appris appliqué pendant l'analyse : probabilité « ballon » de chaque candidat jaune."""

    def __init__(self, clf: BallClassifier):
        self.clf = clf

    def score(self, frame, balls, radii=None):
        radii = radii if radii is not None else [d.r_px for d in balls]
        pts = [_patch(frame, d.u, d.v, r) for d, r in zip(balls, radii)]
        ok = [i for i, p in enumerate(pts) if p is not None]
        out = [0.0] * len(balls)
        if ok:
            pr = self.clf.proba(features([pts[i] for i in ok]))
            for i, p in zip(ok, pr):
                out[i] = float(p)
        return out


SHIPPED = Path(__file__).resolve().parent.parent / "models" / "ballon_tri.npz"
SHIPPED_COLOR = "jaune"          # modèle livré éventuel (aucun aujourd'hui : celui appris sur GWP–CNM suivait en
                                 # fait des objets jaunes, le ballon du match étant tricolore — retiré)
_CACHE: dict = {}


def choose_model(job_dir, ball_color):
    """Modèle du tri à utiliser : celui appris sur CE match (job_dir/ballon_tri.npz) d'abord ; sinon le modèle
    livré, seulement si le ballon est de la même couleur que celui sur lequel il a été appris. Un ballon d'une
    autre couleur n'est jamais trié par un modèle « jaune »."""
    import os
    if os.environ.get("AQUAMETRIC_BALL_SORTER_OFF") == "1":
        return None
    own = Path(job_dir) / "ballon_tri.npz"
    if own.exists():
        return own
    if ball_color == SHIPPED_COLOR and SHIPPED.exists():
        return SHIPPED
    return None


def load_sorter(path):
    if not path:
        return None
    path = str(path)
    if path not in _CACHE:
        try:
            clf = BallClassifier.load(path)
            n_feat = features(np.zeros((1, PATCH, PATCH, 3), np.uint8)).shape[1]
            _CACHE[path] = Sorter(clf) if clf.w.shape[0] == n_feat else None   # modèle d'une version antérieure
        except Exception:  # noqa: BLE001
            _CACHE[path] = None
    return _CACHE[path]
