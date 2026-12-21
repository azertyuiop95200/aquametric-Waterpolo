"""Contrôle et correction de la calibration automatique par le PLAN D'EAU (R29).

Constat sur le vrai match : certaines fenêtres de 2 min sont mal calibrées (bassin projeté de travers, caméra
placée à 2 m du bord au lieu de ~9 m), et tout ce qui en découle est faux (joueuses hors du bassin, pistes
cassées). Le plan d'eau, lui, se voit sur chaque image : son contour (bord opposé, extrémités du bassin) est un
repère robuste, indépendant des lignes d'eau et des panneaux.

Méthode :
1. pour une image toutes les `step_s` secondes : masque de l'eau (teinte cyan/verte), contour, carte des
   distances au contour ;
2. le contour du bassin (25 × 20 m, Z = 0) projeté avec la caméra courante doit tomber sur ce contour :
   on ajuste la rotation et la focale de l'image (centre optique fixé) pour l'y amener ;
3. le centre optique (caméra sur trépied) est commun à tout le fichier : il est réajusté sur l'ensemble des
   images, puis les rotations de nouveau (deux passes) ;
4. chaque image reçoit un indice de recouvrement (IoU entre le bassin projeté et l'eau vue). En dessous du
   seuil, l'instant est déclaré non mesurable : aucune position n'y est produite, plutôt qu'une position fausse.

Le résultat est une trajectoire de caméra corrigée (CorrectedTrack) : mêmes appels que CameraTrack
(camera_at, image_size, center, quality, to_dict) + valid_at(t).
"""
from __future__ import annotations

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot

from .video import open_video
from .camera import Camera
from .detect import _QUAD_EDGES, _fill_convex, _front_points

WORK_W = 640
IOU_OK = 0.80          # au-dessus : calibration fiable à cet instant
IOU_MIN = 0.65         # en dessous : instant non mesurable
EDGE_OK = 4.0          # écart médian (px, image de 640 px) contour du bassin projeté / bord de l'eau vu
EDGE_MAX = 12.0        # au-delà : instant non mesurable
UNRELIABLE_EDGE_PX = 20.0  # écart médian du fichier au-delà : bord de l'eau détecté inexploitable
UNRELIABLE_IOU = 0.6       # IoU médiane du fichier en dessous : idem


def water_mask(bgr):
    """Plan d'eau : plus grande région cyan/verte, trous (joueuses, lignes d'eau, reflets) bouchés."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (65, 40, 50), (105, 255, 255))
    k = max(5, bgr.shape[1] // 60) | 1
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    if n <= 1:
        return np.zeros_like(m)
    big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    m = np.where(lab == big, 255, 0).astype(np.uint8)
    # trous intérieurs (joueuses, bouées, lignes d'eau) : régions non-eau qui ne touchent pas le bord de l'image
    inv = cv2.bitwise_not(m)
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats(inv, 8)
    h, w = m.shape
    for i in range(1, n2):
        x, y, bw, bh = st2[i, :4]
        if x > 0 and y > 0 and x + bw < w and y + bh < h:
            m[lab2 == i] = 255
    return m


def _outline(L, W, step=0.25, m=(0.0, 0.0, 0.0, 0.0)):
    """Contour du PLAN D'EAU : le terrain (L × W) plus les marges d'eau au-delà des lignes de but et des
    bords (m = gauche, droite, côté caméra, bord opposé ; propres au bassin, ajustées une fois par fichier)."""
    x0, x1, y0, y1 = -m[0], L + m[1], -m[2], W + m[3]
    xs = np.linspace(x0, x1, int(round(L / step)) + 1)        # nombre de points fixe (optimiseur)
    ys = np.linspace(y0, y1, int(round(W / step)) + 1)
    pts = [np.c_[xs, np.full_like(xs, y1)], np.c_[xs, np.full_like(xs, y0)],
           np.c_[np.full_like(ys, x0), ys], np.c_[np.full_like(ys, x1), ys]]
    P = np.concatenate(pts)
    return np.c_[P, np.zeros(len(P))]


class _Frame:
    def __init__(self, bgr, scale):
        small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        self.mask = water_mask(small)
        self.water = float(self.mask.mean() / 255)
        edge = cv2.morphologyEx(self.mask, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        # le bas et les côtés de l'image ne sont pas des bords du bassin
        edge[-2:, :] = 0
        edge[:, :2] = 0
        edge[:, -2:] = 0
        self.dist = cv2.distanceTransform(cv2.bitwise_not(edge), cv2.DIST_L2, 3)
        self.h, self.w = self.mask.shape


def _camera(rvec, logf, C, size):
    w, h = size
    R = Rot.from_rotvec(rvec).as_matrix()
    f = float(np.exp(logf))
    K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
    return Camera(K, R, -R @ C, (w, h))


def _visible(cam: Camera, fr: _Frame, outline, scale):
    Xc = outline @ cam.R.T + cam.t
    uv = cam.project(outline) * scale
    return (Xc[:, 2] > 0.5) & (uv[:, 0] >= 2) & (uv[:, 0] < fr.w - 2) & (uv[:, 1] >= 2) & (uv[:, 1] < fr.h - 3), uv


def _residuals(cam: Camera, fr: _Frame, pts, scale, cap=25.0):
    """Distance (px, image réduite) des points `pts` du contour projeté au contour de l'eau ; un point sorti
    de l'image ou passé derrière la caméra vaut `cap` (taille de vecteur fixe pour l'optimiseur)."""
    ok, uv = _visible(cam, fr, pts, scale)
    out = np.full(len(pts), cap)
    if ok.any():
        d = cv2.remap(fr.dist, uv[ok, 0].astype(np.float32).reshape(-1, 1),
                      uv[ok, 1].astype(np.float32).reshape(-1, 1), cv2.INTER_LINEAR).ravel()
        out[ok] = np.minimum(d, cap)
    return out


def iou(cam: Camera, fr: _Frame, L, W, scale, m=(0.0, 0.0, 0.0, 0.0)):
    """Recouvrement du bassin projeté et de l'eau vue. P1-190 : une partie du bassin derrière la caméra
    (panoramique vers un but) est découpée par le plan proche au lieu d'être projetée en miroir (IoU faux,
    instant juste jugé douteux) ; plus de mise à zéro arbitraire quand la moitié du contour est hors champ."""
    poly = np.array([[-m[0], -m[2], 0], [L + m[1], -m[2], 0], [L + m[1], W + m[3], 0], [-m[0], W + m[3], 0]], float)
    pm = np.zeros_like(fr.mask)
    _fill_convex(pm, _front_points(cam, poly, _QUAD_EDGES) * scale)
    inter = cv2.countNonZero(cv2.bitwise_and(pm, fr.mask))
    union = cv2.countNonZero(cv2.bitwise_or(pm, fr.mask))
    return inter / union if union else 0.0


def edge_error(cam: Camera, fr: _Frame, L, W, scale, m=(0.0, 0.0, 0.0, 0.0)):
    """Écart médian (px) entre le contour du bassin projeté (parties visibles) et le bord de l'eau vu.
    Bien plus sensible que l'IoU à une rotation de quelques degrés."""
    outline = _outline(L, W, 0.5, m)
    vis, _ = _visible(cam, fr, outline, scale)
    if vis.sum() < 10:
        return 99.0
    return float(np.median(_residuals(cam, fr, outline[vis], scale, cap=60.0)))


def refine_frame(cam: Camera, fr: _Frame, L, W, scale, m=(0.0, 0.0, 0.0, 0.0), max_nfev=40):
    """Rotation + focale ajustées pour amener le contour du bassin projeté sur le contour de l'eau."""
    outline = _outline(L, W, m=m)
    vis, _ = _visible(cam, fr, outline, scale)
    pts = outline[vis]
    if len(pts) < 20:
        return cam
    C = cam.center
    x0 = np.r_[Rot.from_matrix(cam.R).as_rotvec(), np.log(cam.K[0, 0])]

    def res(x):
        r = _residuals(_camera(x[:3], x[3], C, cam.image_size), fr, pts, scale)
        return np.r_[r, 30 * (x[:3] - x0[:3]), 30 * (x[3] - x0[3])]          # rester proche du départ (pas de saut aberrant)

    sol = least_squares(res, x0, loss="soft_l1", f_scale=3.0, max_nfev=max_nfev, diff_step=1e-4)
    return _camera(sol.x[:3], sol.x[3], C, cam.image_size)


def refine_margins(cams, frames, L, W, scale, m0=(1.0, 1.0, 0.5, 0.5)):  # noqa: E501
    """Marges d'eau du bassin (au-delà des lignes de but et des bords), caméras fixées : propres au bassin,
    estimées sur l'ensemble des images (robuste aux images mal calibrées)."""
    idx = np.linspace(0, len(cams) - 1, min(len(cams), 60)).astype(int)

    def res(m):
        out = []
        p = _outline(L, W, m=m)
        for i in idx:
            r = _residuals(cams[i], frames[i], p, scale)
            out.append(np.minimum(r, 25.0)[::2])
        return np.concatenate(out)

    sol = least_squares(res, np.asarray(m0, float), bounds=([0, 0, 0, 0], [5, 5, 5, 5]), loss="soft_l1",
                        f_scale=3.0, max_nfev=40)
    return tuple(float(v) for v in sol.x)


def refine_global(cams, frames, L, W, scale, m0=(1.0, 1.0, 0.5, 0.5)):
    """Paramètres communs au fichier, rotations et focales fixées : centre optique (trépied) et marges d'eau
    du bassin (au-delà des lignes de but et des bords)."""
    C0 = np.median([c.center for c in cams], axis=0)
    idx = np.linspace(0, len(cams) - 1, min(len(cams), 40)).astype(int)     # 40 images suffisent
    sets = []
    for i in idx:
        vis, _ = _visible(cams[i], frames[i], _outline(L, W, m=m0), scale)
        sets.append((i, vis))

    def res(x):
        C, m = x[:3], x[3:]
        out = []
        for i, vis in sets:
            c = cams[i]
            p = _outline(L, W, m=m)
            if len(p) != len(vis) or not vis.any():
                continue
            out.append(_residuals(Camera(c.K, c.R, -c.R @ C, c.image_size), frames[i], p[vis][::3], scale))
        return np.concatenate(out + [0.3 * (C - C0)]) if out else 0.3 * (C - C0)

    x0 = np.r_[C0, m0]
    lb = np.r_[C0 - 15, [0, 0, 0, 0]]
    ub = np.r_[C0 + 15, [5, 5, 5, 5]]
    sol = least_squares(res, np.clip(x0, lb + 1e-6, ub - 1e-6), bounds=(lb, ub), loss="soft_l1", f_scale=3.0,
                        max_nfev=40)
    return sol.x[:3], tuple(float(v) for v in sol.x[3:])


class CorrectedTrack:
    """Trajectoire de caméra corrigée par le plan d'eau : centre commun, rotation/focale par image clé,
    interpolées ; valid_at(t) faux là où le bassin projeté ne recouvre pas l'eau vue."""

    def __init__(self, base, times, rotvecs, logfs, ious, center, quality, errs=None):
        self.base = base
        self.kt = np.asarray(times, float)
        self.rotvecs = np.asarray(rotvecs, float)
        self.logfs = np.asarray(logfs, float)
        self.ious = np.asarray(ious, float)
        self.center = np.asarray(center, float)
        self.image_size = tuple(base.image_size)
        self.check = quality                       # qualité du contrôle par le plan d'eau
        self.quality = dict(getattr(base, "quality", {}) or {})
        self.quality["controle_eau"] = quality
        self.times = base.times                   # intervalle couvert (comme CameraTrack / PiecewiseTrack)
        self.errs = np.asarray(errs if errs is not None else np.zeros(len(self.kt)), float)

    def _interp(self, t):
        if len(self.kt) == 0:
            return None
        if t <= self.kt[0] or len(self.kt) == 1:
            return 0, 0, 0.0
        if t >= self.kt[-1]:
            return len(self.kt) - 1, len(self.kt) - 1, 0.0
        j = int(np.searchsorted(self.kt, t))
        a = (t - self.kt[j - 1]) / (self.kt[j] - self.kt[j - 1])
        return j - 1, j, a

    def camera_at(self, t):
        base = self.base.camera_at(t)
        ij = self._interp(float(t))
        if ij is None:
            return base
        i, j, a = ij
        # correction relative (Δrotation, Δfocale) mesurée aux images clés, interpolée entre elles
        dR = Rot.from_rotvec((1 - a) * self.rotvecs[i] + a * self.rotvecs[j]).as_matrix()
        df = (1 - a) * self.logfs[i] + a * self.logfs[j]
        # instants non corrigés : caméra d'origine intacte (son propre centre) ; instants corrigés : centre
        # commun du trépied ; entre les deux, transition progressive
        fixed = (np.abs(self.rotvecs).sum(axis=1) > 0) | (self.logfs != 0)
        wgt = (1 - a) * float(fixed[i]) + a * float(fixed[j])
        if wgt == 0.0:
            return base
        R = dR @ base.R
        K = base.K.copy()
        K[0, 0] *= np.exp(df)
        K[1, 1] *= np.exp(df)
        C = (1 - wgt) * np.asarray(base.center, float) + wgt * self.center
        return Camera(K, R, -R @ C, self.image_size, base.reproj_error_px)

    def valid_at(self, t):
        if len(self.kt) == 0:
            return True
        return (float(np.interp(t, self.kt, self.ious)) >= IOU_MIN
                and float(np.interp(t, self.kt, self.errs)) <= float(self.check.get("seuil_px", EDGE_MAX)))

    def to_dict(self):
        return {"correction_eau": {"times": self.kt.tolist(), "rotvecs": self.rotvecs.tolist(),
                                   "logfs": self.logfs.tolist(), "ious": self.ious.tolist(),
                                   "errs": self.errs.tolist(),
                                   "center": self.center.tolist(), "quality": self.check},
                "base": self.base.to_dict()}

    @staticmethod
    def from_dict(d, base_loader):
        c = d["correction_eau"]
        return CorrectedTrack(base_loader(d["base"]), c["times"], c["rotvecs"], c["logfs"], c["ious"],
                              c["center"], c["quality"], c.get("errs"))


def correct_track(track, video, L=25.0, W=20.0, start_s=0.0, end_s=None, step_s=2.0, progress=None,
                  log=lambda *a: None, center_hint=None) -> CorrectedTrack:
    """Contrôle et corrige `track` sur la vidéo ; retourne la trajectoire corrigée et sa qualité."""
    cap = open_video(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    from .videoinfo import duration_s
    dur = duration_s(cap, fps)  # P2-201 : nombre d'images négatif (WebM de navigateur) = durée inconnue
    end = min(end_s, dur) if (end_s and dur) else (end_s or dur or 0.0)
    w, h = track.image_size
    scale = WORK_W / float(w)
    times = np.arange(start_s + 0.5, end - 0.25, step_s)
    frames, ts = [], []
    k_target = [int(round(t * fps)) for t in times]
    cap.set(cv2.CAP_PROP_POS_FRAMES, k_target[0] if k_target else 0)
    k = k_target[0] if k_target else 0
    for i, kt in enumerate(k_target):
        while k < kt:
            if not cap.grab():
                break
            k += 1
        ok, fr = cap.read()
        k += 1
        if not ok:
            break
        f = _Frame(fr, scale)
        if f.water > 0.05:
            frames.append(f)
            ts.append(times[i])
        if progress and i % 10 == 0:
            progress(int(40 * i / max(1, len(k_target))), f"Contrôle de la calibration : image {i}/{len(k_target)}")
    cap.release()
    if not frames:
        return CorrectedTrack(track, [], [], [], [], track.center, {"controle": "aucune image d'eau"})
    base = [track.camera_at(t) for t in ts]
    # 1) marges d'eau du bassin avec les caméras telles quelles (la plupart des instants sont justes),
    #    puis de nouveau sur les seuls instants cohérents (une fenêtre fausse ne doit pas déformer le bassin)
    m = refine_margins(base, frames, L, W, scale)
    e0 = np.array([edge_error(c, f, L, W, scale, m) for c, f in zip(base, frames)])
    keep = e0 <= max(EDGE_OK, float(np.median(e0)) * 1.5)
    if 3 <= keep.sum() < len(base):
        m = refine_margins([c for c, k in zip(base, keep) if k], [f for f, k in zip(frames, keep) if k], L, W, scale, m)
        e0 = np.array([edge_error(c, f, L, W, scale, m) for c, f in zip(base, frames)])
    iou0 = np.array([iou(c, f, L, W, scale, m) for c, f in zip(base, frames)])
    # seuils relatifs au fichier : la plupart des instants sont justes, et l'écart « normal » dépend de la
    # netteté du bord de l'eau (reflets, compression, version d'OpenCV). Seuls les instants nettement hors
    # norme sont touchés : une calibration juste n'est jamais modifiée.
    ref = float(np.median(e0))
    if ref > UNRELIABLE_EDGE_PX or float(np.median(iou0)) < UNRELIABLE_IOU:
        # le bord de l'eau vu ne ressemble pas au bassin modélisé (reflets, bâches, plan serré) : le contrôle
        # n'est pas fiable sur cette vidéo, il ne doit ni corriger ni exclure (sinon il jette des instants justes)
        quality = {"controle": "non applicable (bord de l'eau mal visible)", "images": len(ts), "corrigees": 0,
                   "ecart_bord_avant_px": round(ref, 1), "iou_avant_median": round(float(np.median(iou0)), 3),
                   "fiable_pct": None, "non_mesurable_pct": 0.0, "seuil_px": 1e9}
        log(f"contrôle calibration non applicable : écart médian {ref:.0f} px, IoU {np.median(iou0):.2f}")
        if progress:
            progress(100, "Contrôle de la calibration : non applicable sur cette vidéo")
        n = len(ts)
        return CorrectedTrack(track, ts, np.zeros((n, 3)), np.zeros(n), np.ones(n), np.asarray(track.camera_at(ts[0]).center, float),
                              quality, np.zeros(n))
    e_bad = max(EDGE_MAX, 2.5 * ref)
    e_ok = max(EDGE_OK, 1.5 * ref)
    good = (e0 <= e_bad) & (iou0 >= IOU_MIN)
    # 2) centre optique commun = celui des instants fiables (caméra sur trépied)
    C = np.median([c.center for c, g in zip(base, good) if g], axis=0) if good.any() else \
        np.median([c.center for c in base], axis=0)
    if center_hint is not None and good.mean() < 0.5:
        # match à la chaîne : la caméra (trépied) n'a pas bougé depuis le quart-temps précédent, dont le
        # centre est mieux établi que celui de ce fichier
        C = np.asarray(center_hint, float)
        log(f"contrôle calibration : centre de la caméra repris du fichier précédent {np.round(C, 1).tolist()}")
    # 3) instants douteux seulement : rotation + focale réajustées sur le plan d'eau (centre commun) ;
    #    la correction n'est retenue que si elle rapproche nettement le bassin projeté du bord de l'eau
    rotvecs, logfs, ious, errs = [], [], [], []
    n_fixed = 0
    for i, (b, f) in enumerate(zip(base, frames)):
        keep_base = True
        if not good[i]:
            c = refine_frame(Camera(b.K, b.R, -b.R @ C, b.image_size), f, L, W, scale, m, max_nfev=60)
            e1 = edge_error(c, f, L, W, scale, m)
            if e1 <= e_ok and e1 < 0.6 * e0[i]:
                rotvecs.append(Rot.from_matrix(c.R @ b.R.T).as_rotvec())
                logfs.append(float(np.log(c.K[0, 0] / b.K[0, 0])))
                ious.append(float(iou(c, f, L, W, scale, m)))
                errs.append(e1)
                n_fixed += 1
                keep_base = False
        if keep_base:
            rotvecs.append(np.zeros(3)); logfs.append(0.0); ious.append(float(iou0[i])); errs.append(float(e0[i]))
        if progress and i % 10 == 0:
            progress(45 + int(50 * i / max(1, len(base))), f"Contrôle de la calibration : correction {i}/{len(base)}")
    ious = np.array(ious)
    errs = np.array(errs)
    ok_after = (errs <= e_ok) & (ious >= IOU_OK)
    bad_after = (errs > e_bad) | (ious < IOU_MIN)
    quality = {"controle": "plan d'eau", "images": len(ts), "corrigees": n_fixed,
               "ecart_bord_avant_px": round(float(np.median(e0)), 1),
               "ecart_bord_apres_px": round(float(np.median(errs)), 1),
               "iou_avant_median": round(float(np.median(iou0)), 3),
               "iou_apres_median": round(float(np.median(ious)), 3),
               "fiable_pct": round(100 * float(ok_after.mean()), 1),
               "non_mesurable_pct": round(100 * float(bad_after.mean()), 1),
               "camera_m": [round(float(v), 1) for v in C], "marges_eau_m": [round(v, 2) for v in m],
               "seuil_px": round(e_bad, 1)}
    quality = {k: v for k, v in quality.items()}
    log(f"contrôle calibration : écart au bord de l'eau {quality['ecart_bord_avant_px']} -> "
        f"{quality['ecart_bord_apres_px']} px, {n_fixed} image(s) corrigée(s), fiable {quality['fiable_pct']} %, "
        f"non mesurable {quality['non_mesurable_pct']} %, caméra {quality['camera_m']}")
    if progress:
        progress(100, "Contrôle de la calibration terminé")
    return CorrectedTrack(track, ts, rotvecs, logfs, ious, C, quality, errs)


def load_track(d):
    """Trajectoire de caméra enregistrée (camera_track.json) : CorrectedTrack, PiecewiseTrack ou CameraTrack."""
    from .autocalib import PiecewiseTrack
    if "correction_eau" in d:
        return CorrectedTrack.from_dict(d, PiecewiseTrack.from_dict)
    return PiecewiseTrack.from_dict(d)
