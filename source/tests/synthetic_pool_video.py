"""Vidéo de bassin SYNTHÉTIQUE à vérité terrain connue (positions en mètres) pour mesurer le pipeline de suivi.

Rendu volontairement simple : bassin bleu vu en perspective depuis la tribune, tribune texturée (repères fixes
pour la compensation de caméra), bonnets foncés (équipe A) et blancs (équipe B) avec un visage. Sert à vérifier
que la chaîne image -> mètres -> pistes -> distances ne fabrique pas d'erreurs systématiques ; ce n'est PAS une
mesure de précision sur un vrai match (reflets, éclaboussures, occlusions et identités ne sont pas simulés).
"""
from math import cos, pi, sin

import cv2
import numpy as np

W, H = 1280, 720
# Coins du bassin 25 x 20 m dans l'image (vue tribune) : (x, y) bassin -> pixel.
POOL_PX = {(0.0, 0.0): (90.0, 690.0), (25.0, 0.0): (1190.0, 690.0), (25.0, 20.0): (1010.0, 250.0), (0.0, 20.0): (270.0, 250.0)}


def homography_pool_to_image():
    src = np.float32(list(POOL_PX.keys()))
    dst = np.float32(list(POOL_PX.values()))
    return cv2.getPerspectiveTransform(src, dst)


def calibration(pool_points=None):
    """Calibration au format de ``analytics.pipeline`` (4 coins cliqués « parfaitement »)."""
    pts = [[u, v, x, y] for (x, y), (u, v) in POOL_PX.items()]
    return {"categorie": "femmes", "image_cle_s": 0.0, "points": pts, "attaque": {"A": "droite", "B": "gauche"}}


def trajectories(duration_s, fps):
    """{(équipe, n): [(t, x, y), ...]} — 6 joueuses par équipe, mouvements lents et réguliers (≤ 1,5 m/s)."""
    out = {}
    for team, base_x in (("A", 7.0), ("B", 17.0)):
        for n in range(6):
            cx, cy = base_x + (n % 2) * 2.5, 4.0 + n * 2.4
            r, w = 1.2 + 0.2 * n, 2 * pi / (14.0 + n)
            ph = n * 0.7 + (0 if team == "A" else 1.3)
            out[(team, n)] = [(i / fps, cx + r * cos(w * i / fps + ph), cy + r * sin(w * i / fps + ph))
                              for i in range(int(duration_s * fps))]
    return out


def ground_truth_distance(points):
    a = np.asarray(points, float)
    return float(np.hypot(np.diff(a[:, 1]), np.diff(a[:, 2])).sum())


def _background(rng):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (70, 95, 120)  # tribune brune (hors teintes eau / peau / bonnets)
    for _ in range(900):     # texture fixe : repères ORB pour la compensation de caméra
        x, y = int(rng.integers(0, W)), int(rng.integers(0, 240))
        c = tuple(int(v) for v in rng.integers(40, 160, 3))
        c = (c[0] // 2 + 30, c[1] // 2 + 50, c[2] // 2 + 70)
        cv2.rectangle(img, (x, y), (x + int(rng.integers(4, 22)), y + int(rng.integers(4, 22))), c, -1)
    poly = np.int32([POOL_PX[(0.0, 0.0)], POOL_PX[(25.0, 0.0)], POOL_PX[(25.0, 20.0)], POOL_PX[(0.0, 20.0)]])
    cv2.fillPoly(img, [poly], (200, 130, 30))  # eau bleue
    for x in range(0, W, 40):  # bord inférieur texturé (côté caméra)
        cv2.rectangle(img, (x, 700), (x + 18, 719), (60 + x % 80, 90, 110), -1)
    return img


def render(path, duration_s=12.0, fps=10, seed=3, pan_px_per_s=0.0):
    """Écrit la vidéo ; renvoie les trajectoires vérité terrain. ``pan_px_per_s`` simule un panoramique."""
    rng = np.random.default_rng(seed)
    base = _background(rng)
    Hm = homography_pool_to_image()
    gt = trajectories(duration_s, fps)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (W, H))
    for i in range(int(duration_s * fps)):
        f = base.copy()
        for (team, _n), pts in gt.items():
            _, x, y = pts[i]
            u, v = cv2.perspectiveTransform(np.float32([[[x, y]]]), Hm)[0, 0]
            r = int(round(6 + 5 * (v - 250) / 440))  # plus gros près de la caméra
            cv2.ellipse(f, (int(u), int(v + r * 1.1)), (int(r * 1.3), int(r * 1.0)), 0, 0, 360, (120, 160, 220), -1)  # visage + épaules
            cv2.circle(f, (int(u), int(v)), r, (35, 20, 10) if team == "A" else (240, 240, 240), -1)       # bonnet
        if pan_px_per_s:
            M = np.float32([[1, 0, -pan_px_per_s * i / fps], [0, 1, 0]])
            f = cv2.warpAffine(f, M, (W, H), borderMode=cv2.BORDER_REPLICATE)
        vw.write(f)
    vw.release()
    return gt
