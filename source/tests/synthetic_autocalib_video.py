"""Vidéo de bassin SYNTHÉTIQUE pour éprouver la calibration AUTOMATIQUE (``tracking3d.autocalib``) sans clic.

Caméra sur trépied (centre fixe) qui panoramique lentement, décor fixe texturé au-dessus de l'eau (repères ORB),
panneaux à bords verticaux (verticale du monde), ligne d'eau du bord opposé aux couleurs réglementaires (rouge
0–2 m, jaune 2–5 m, vert au milieu), buts blancs. Vérité terrain connue : la caméra de chaque image.

Ce n'est PAS une mesure de précision sur un vrai match (reflets, éclaboussures, joueuses, zooms et coupures de
réalisation ne sont pas simulés) : le banc vérifie seulement que la chaîne « vidéo -> caméra -> repères du bassin »
retrouve une géométrie connue, de bout en bout, sans simulation de la calibration.
"""
from __future__ import annotations

from math import cos, pi, sin

import cv2
import numpy as np

from tracking3d.synthetic import look_at

W_PX, H_PX = 1280, 720
CENTER = (12.5, -9.0, 7.0)
FOCAL = 760.0


def camera_at(t: float, duration_s: float, length: float = 25.0, width: float = 20.0, zoom: float = 0.0):
    """Panoramique lent et régulier d'un but à l'autre puis retour (une période sur la durée).

    ``zoom`` > 0 : la focale varie aussi pendant le panoramique (×(1 + zoom) au plus serré, deux cycles sur la durée),
    comme la caméra sur trépied qui panoramique ET zoome de P0-14."""
    tx = length / 2 + 5.0 * sin(2 * pi * t / duration_s)
    f = FOCAL * (1.0 + zoom * 0.5 * (1.0 - cos(4 * pi * t / duration_s)))
    return look_at(CENTER, (tx, width / 2, 0.0), f, (W_PX, H_PX))


def _not_water(col):
    """Couleur de décor jamais prise pour de l'eau (teinte turquoise saturée exclue, cf. ``autocalib.water_mask``)."""
    h, sat, v = cv2.cvtColor(np.uint8([[col]]), cv2.COLOR_BGR2HSV)[0, 0]
    return (int(col[2]), int(col[1]), int(col[0])) if 65 <= h <= 105 and sat >= 50 and v >= 50 else col


def _scene(length: float, width: float, seed: int):
    """Polygones 3D fixes (couleur BGR), du plus loin au plus proche."""
    rng = np.random.default_rng(seed)
    polys = []
    back = width + 4.0
    # mur du fond (décor) : fond brun, puis panneaux à bords verticaux nets, puis texture fine
    polys.append(([[-30, back, 0], [length + 30, back, 0], [length + 30, back, 12], [-30, back, 12]], (70, 95, 120)))
    for x in np.arange(-26.0, length + 26.0, 3.0):
        col = _not_water(tuple(int(c) for c in rng.integers(20, 235, 3)))
        polys.append(([[x, back - 0.01, 0.6], [x + 2.4, back - 0.01, 0.6], [x + 2.4, back - 0.01, 2.2],
                       [x, back - 0.01, 2.2]], col))
    for _ in range(1400):
        x, z = rng.uniform(-28, length + 28), rng.uniform(2.4, 11.5)
        dx, dz = rng.uniform(0.15, 0.9), rng.uniform(0.15, 0.9)
        col = _not_water(tuple(int(c) for c in rng.integers(30, 200, 3)))
        polys.append(([[x, back - 0.02, z], [x + dx, back - 0.02, z], [x + dx, back - 0.02, z + dz],
                       [x, back - 0.02, z + dz]], col))
    # plage du bord opposé (gris clair, non saturé) puis plage côté caméra
    polys.append(([[-30, width, 0], [length + 30, width, 0], [length + 30, back, 0], [-30, back, 0]], (175, 180, 185)))
    polys.append(([[-8, -2.5, 0], [length + 8, -2.5, 0], [length + 8, 0, 0], [-8, 0, 0]], (175, 180, 185)))
    for _ in range(500):  # texture du sol (fixe, hors de l'eau)
        x, y = rng.uniform(-28, length + 28), rng.uniform(width + 0.6, back - 0.2)
        g = int(rng.integers(90, 160))
        col = (g, g + 4, g + 8)  # sol gris (peu saturé : jamais pris pour la ligne d'eau)
        polys.append(([[x, y, 0], [x + 0.3, y, 0], [x + 0.3, y + 0.3, 0], [x, y + 0.3, 0]], col))
    return polys


def _rope(length: float, width: float, zone: float = 5.0):
    """Segments de la ligne d'eau du bord opposé (rouge / jaune / vert) posée sur l'eau, juste devant le bord."""
    red, yellow, green = (30, 30, 220), (20, 210, 235), (60, 170, 50)
    return [((0.0, 2.0), red), ((2.0, zone), yellow), ((zone, length - zone), green),
            ((length - zone, length - 2.0), yellow), ((length - 2.0, length), red)]


def _fill(img, cam, pts, col):
    X = np.asarray(pts, float)
    depth = (X @ cam.R.T + cam.t)[:, 2]
    if (depth <= 0.1).any():
        return
    cv2.fillPoly(img, [np.round(cam.project(X)).astype(np.int32)], col, cv2.LINE_AA)


def render(path, duration_s: float = 30.0, fps: float = 10.0, length: float = 25.0, width: float = 20.0, seed: int = 5,
           players: dict | None = None, zoom: float = 0.0, ball: list | None = None):
    """Écrit la vidéo ; renvoie ``camera_at`` (vérité terrain : caméra de l'instant t).

    ``players`` : {(équipe, n): [(t, x, y), ...]} une position par image (ex. ``synthetic_pool_video.trajectories``) ;
    bonnet foncé (A), blanc (B) ou rouge (gardienne, équipe « GK ») à 0,2 m au-dessus de l'eau, visage dessous, de la plus éloignée à la plus proche.
    ``ball`` (P2-310) : [(x, y, z) ou None, ...] une position par image ; ballon jaune de 0,11 m de rayon, dessiné
    par-dessus les joueuses (vérité terrain : ``ball_trajectory``)."""
    scene = _scene(length, width, seed)
    tex_rng = np.random.default_rng(seed + 1)
    noise = [cv2.GaussianBlur(tex_rng.normal(0, 1, (H_PX // 4, W_PX // 4)).astype(np.float32), (0, 0), 2)
             for _ in range(3)]
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W_PX, H_PX))
    for k in range(int(duration_s * fps)):
        t = k / fps
        cam = camera_at(t, duration_s, length, width, zoom)
        img = np.full((H_PX, W_PX, 3), (150, 150, 150), np.uint8)  # gris neutre (ni eau, ni peau, ni bonnet)
        for pts, col in scene:
            _fill(img, cam, pts, col)
        # eau turquoise légèrement agitée (texture qui bouge : pas un repère fixe)
        water = np.zeros((H_PX, W_PX), np.uint8)
        _fill(water, cam, [[-1.0, 0, 0], [length + 1.0, 0, 0], [length + 1.0, width, 0], [-1.0, width, 0]], 255)
        tex = cv2.resize(noise[k % 3], (W_PX, H_PX))
        wimg = np.clip(np.array((165, 160, 40), np.float32) + tex[..., None] * np.array([16, 12, 6]), 0, 255)
        img[water > 0] = wimg.astype(np.uint8)[water > 0]
        # ligne d'eau du bord opposé : bande de flotteurs sur l'eau, contre le bord (y = largeur)
        for (x0, x1), col in _rope(length, width):
            _fill(img, cam, [[x0, width - 0.12, 0.02], [x1, width - 0.12, 0.02], [x1, width, 0.02],
                             [x0, width, 0.02]], col)
        for gx in (0.0, length):  # buts
            p = cam.project([[gx, width / 2 - 1.5, 0], [gx, width / 2 - 1.5, 0.9], [gx, width / 2 + 1.5, 0.9],
                             [gx, width / 2 + 1.5, 0]]).astype(np.int32)
            cv2.polylines(img, [p], False, (245, 245, 245), 3)
        for (team, _n), pts in sorted((players or {}).items(), key=lambda kv: -kv[1][min(k, len(kv[1]) - 1)][2]):
            _, x, y = pts[min(k, len(pts) - 1)]
            cap_c = np.array([x, y, 0.2])
            r = float(cam.apparent_radius_px(cap_c, 0.11))
            (u, v), (fu, fv) = cam.project(np.array([cap_c, [x, y, 0.05]]))
            cv2.ellipse(img, (int(fu), int(fv + r)), (int(r * 1.3), int(r)), 0, 0, 360, (120, 160, 220), -1)
            cv2.circle(img, (int(round(u)), int(round(v))), max(2, int(round(r))),
                       (35, 20, 10) if team == "A" else (30, 30, 215) if team == "GK" else (240, 240, 240), -1,
                       cv2.LINE_AA)
        bp = ball[k] if ball is not None and k < len(ball) else None
        if bp is not None:
            r = float(cam.apparent_radius_px(np.asarray(bp, float), 0.11))
            (u, v), = cam.project(np.asarray([bp], float))
            cv2.circle(img, (int(round(u)), int(round(v))), max(2, int(round(r))), (40, 215, 250), -1, cv2.LINE_AA)
        vw.write(img)
    vw.release()
    return lambda t: camera_at(t, duration_s, length, width, zoom)


def ball_trajectory(players: dict, duration_s: float, fps: float):
    """Vérité terrain du ballon (P2-310) : tenu en main (0,45 m) par une joueuse, passes en cloche balistiques
    (1 s de vol, sommet ~1,7 m) vers la joueuse suivante, posé sur l'eau (0,11 m) quelques instants. Renvoie
    ([(x, y, z), ...], [phase, ...]) avec phase « main », « vol » ou « eau » pour chaque image."""
    from tracking3d.ball3d import simulate

    order = [("B", 0), ("A", 2), ("B", 3), ("A", 5), ("B", 4), ("A", 1), ("B", 1), ("A", 4)]
    n = int(duration_s * fps)
    hold, fly, water = int(1.6 * fps), int(1.0 * fps), int(0.8 * fps)
    pos, phase = [], []
    i = 0
    while len(pos) < n:
        who, nxt = order[i % len(order)], order[(i + 1) % len(order)]
        for _ in range(hold):
            k = min(len(pos), n - 1)
            _, x, y = players[who][k]
            pos.append((x + 0.25, y - 0.15, 0.45))
            phase.append("main")
        k0 = min(len(pos), n - 1)
        a = np.array(pos[-1])
        k1 = min(k0 + fly, n - 1)
        _, bx, by = players[nxt][k1]
        b = np.array([bx + 0.25, by - 0.15, 0.45 if i % 3 else 0.11])
        T = fly / fps
        v0 = (b - a) / T
        v0[2] += 0.5 * 9.81 * T
        # vol balistique avec la traînée de l'air du modèle (le ballon tombe un peu court de la receveuse)
        for p in simulate(a, v0, np.arange(1, fly + 1) / fps):
            pos.append((float(p[0]), float(p[1]), max(0.11, float(p[2]))))
            phase.append("vol")
        if i % 3 == 0:
            rest = (pos[-1][0], pos[-1][1], 0.11)
            for _ in range(water):
                pos.append(rest)
                phase.append("eau")
        i += 1
    return pos[:n], phase[:n]
