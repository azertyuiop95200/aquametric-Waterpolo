"""Génère une vidéo de match synthétique avec vérité terrain exacte, pour valider le pipeline.

Contenu : 6 joueuses + 1 gardienne par équipe (bonnets blancs / bleus / rouges numérotés),
corps sombres, écume, reflets blancs parasites, plots jaunes sur le bord (pièges pour la
détection du ballon), passes et tirs balistiques (gravité + traînée), 1 remplacement
(P5 -> P8) et 1 exclusion de 20 s (D9). Exporte video.mp4, calib_points.json, verite.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares

from .camera import Camera
from .ball3d import simulate

L, W = 25.0, 20.0
CAP_Z, HAND_Z, CAP_R, BALL_R = 0.20, 0.45, 0.11, 0.11


def look_at(C, target, f, size):
    C, target = np.array(C, float), np.array(target, float)
    z = target - C; z /= np.linalg.norm(z)
    x = np.cross(z, [0, 0, 1.0]); x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.stack([x, y, z])
    K = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1]])
    return Camera(K, R, -R @ C, size)


def smooth_path(rng, n, fps, zone, speed=1.4, start=None):
    """Trajectoire lissée vers des points de passage aléatoires dans une zone (x0,x1,y0,y1)."""
    x0, x1, y0, y1 = zone
    p = np.array(start if start is not None else [rng.uniform(x0, x1), rng.uniform(y0, y1)], float)
    v = np.zeros(2)
    out = np.zeros((n, 2))
    target = p.copy()
    t_next = 0
    for k in range(n):
        if k >= t_next:
            target = np.array([rng.uniform(x0, x1), rng.uniform(y0, y1)])
            t_next = k + int(rng.uniform(1.5, 4.5) * fps)
        d = target - p
        dist = np.linalg.norm(d)
        vdes = d / dist * min(speed, dist * 1.2) if dist > 1e-6 else np.zeros(2)
        v += (vdes - v) * min(1, 2.5 / fps)
        p = p + v / fps
        out[k] = p
    return out


def solve_throw(p0, p1, T):
    v = (p1 - p0) / T + np.array([0, 0, 9.81 * T / 2])
    res = least_squares(lambda v: simulate(p0, v, [T])[0] - p1, v)
    return res.x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="synth")
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--fps", type=float, default=25)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--focal", type=float, default=820)
    ap.add_argument("--cam", type=float, nargs=3, default=[12.5, -13.0, 9.0])
    ap.add_argument("--target", type=float, nargs=3, default=[12.5, 9.5, 0.0])
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()
    generate(a)


def generate(a):
    """a : objet avec out, seconds, fps, width, height, focal, cam, target, seed."""
    rng = np.random.default_rng(a.seed)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    size = (a.width, a.height)
    cam = look_at(a.cam, a.target, a.focal, size)
    fps, n = a.fps, int(a.seconds * a.fps)

    # ---------------------------------------------------------------- joueuses
    players = {}
    zA = (3, L - 3, 2, W - 2)
    for num in range(2, 8):
        players[f"P{num}"] = dict(team="A", cls="A", num=num, path=smooth_path(rng, n, fps, zA))
    for num in range(2, 8):
        players[f"D{num}"] = dict(team="B", cls="B", num=num, path=smooth_path(rng, n, fps, zA))
    players["D9"] = players.pop("D7"); players["D9"]["num"] = 9
    players["GP1"] = dict(team="A", cls="GK", num=1, path=smooth_path(rng, n, fps, (0.4, 1.5, 8.5, 11.5), 0.8))
    players["GD1"] = dict(team="B", cls="GK", num=1, path=smooth_path(rng, n, fps, (L - 1.5, L - 0.4, 8.5, 11.5), 0.8))
    present = {k: np.ones(n, bool) for k in players}
    long_clip = a.seconds >= 60
    corner = np.array([0.6, 0.6])
    p8 = smooth_path(rng, n, fps, zA, start=corner)
    players["P8"] = dict(team="A", cls="A", num=8, path=p8)
    present["P8"] = np.zeros(n, bool)
    if long_clip:
        # remplacement P5 -> P8 à 20 s (sortie par le coin de réentrée côté but gauche)
        s, e = int(20 * fps), int(22 * fps)
        p5 = players["P5"]["path"]
        k0 = int(17 * fps)
        for k in range(k0, s):
            p5[k] = p5[k0] + (corner - p5[k0]) * (k - k0) / (s - k0)
        present["P5"][s:] = False
        p8[:e] = corner
        present["P8"][e:] = True
        # exclusion D9 30 s -> 50 s
        s, e = int(30 * fps), int(50 * fps)
        d9 = players["D9"]["path"]; corner_b = np.array([L - 0.6, 0.6])
        k0 = int(27 * fps)
        for k in range(k0, s):
            d9[k] = d9[k0] + (corner_b - d9[k0]) * (k - k0) / (s - k0)
        d9[s:e] = corner_b
        d9[e:] = smooth_path(rng, n - e, fps, zA, start=corner_b)
        present["D9"][s:e] = False
    # pas de chevauchement parfait : écarter les joueuses trop proches (corps)
    keys = list(players)
    for k in range(n):
        for _ in range(2):
            for i in range(len(keys)):
                for j in range(i + 1, len(keys)):
                    pi, pj = players[keys[i]]["path"], players[keys[j]]["path"]
                    if not (present[keys[i]][k] and present[keys[j]][k]):
                        continue
                    d = pj[k] - pi[k]; dist = np.linalg.norm(d)
                    if dist < 0.55:
                        push = (d / (dist + 1e-6)) * (0.55 - dist) / 2
                        pi[k] -= push; pj[k] += push
    for p in players.values():
        p["path"][:, 0] = np.clip(p["path"][:, 0], 0.3, L - 0.3)
        p["path"][:, 1] = np.clip(p["path"][:, 1], 0.3, W - 0.3)

    # ---------------------------------------------------------------- ballon
    ball = np.full((n, 3), np.nan); holder = [None] * n; state = ["inconnu"] * n
    events = []
    k = int(0.5 * fps)
    cur = "P3"
    hand = lambda pid, k: np.r_[players[pid]["path"][k] + [0.25, 0.0], HAND_Z]
    while k < n - 2 * fps:
        hold = int(rng.uniform(1.0, 2.8) * fps)
        for kk in range(k, min(n, k + hold)):
            ball[kk] = hand(cur, kk); holder[kk] = cur; state[kk] = "tenu"
        k += hold
        team = players[cur]["team"]
        r = rng.random()
        cands = [q for q in players if present[q][min(n - 1, k + 30)] and q != cur]
        p0 = ball[k - 1]
        if r < 0.15 and players[cur]["cls"] != "GK":
            # tir sur le but adverse
            gx = L if team == "A" else 0.0
            tgt = np.array([gx, W / 2 + rng.uniform(-1.2, 1.2), rng.uniform(0.2, 0.8)])
            T = np.linalg.norm(tgt[:2] - p0[:2]) / rng.uniform(13, 18)
            T = max(T, 0.3)
            kind = "tir"
            nxt = "GD1" if team == "A" else "GP1"
            arrive = int(round(T * fps))
            v0 = solve_throw(p0, tgt, T)
        else:
            same = [q for q in cands if players[q]["team"] == team and players[q]["cls"] != "GK"]
            other = [q for q in cands if players[q]["team"] != team and players[q]["cls"] != "GK"]
            nxt = rng.choice(other) if (r > 0.88 and other) else rng.choice(same)
            T = rng.uniform(0.6, 1.3)
            arrive = int(round(T * fps)); T = arrive / fps
            tgt = hand(nxt, min(n - 1, k + arrive))
            v0 = solve_throw(p0, tgt, T)
            kind = "passe" if players[nxt]["team"] == team else "perte/interception"
        ts = np.arange(1, arrive + 1) / fps
        P = simulate(p0, v0, ts)
        for i, kk in enumerate(range(k, min(n, k + arrive))):
            ball[kk] = P[i]; state[kk] = "vol"
        events.append(dict(type=kind, frame_debut=k - 1, frame_fin=k + arrive - 1, de=cur, vers=nxt,
                           vitesse_kmh=float(np.linalg.norm(v0) * 3.6), hauteur_max_m=float(P[:, 2].max()),
                           distance_m=float(np.linalg.norm(P[-1, :2] - p0[:2]))))
        k += arrive
        cur = nxt
    for kk in range(k, n):
        ball[kk] = hand(cur, kk); holder[kk] = cur; state[kk] = "tenu"

    # ---------------------------------------------------------------- rendu
    w, h = size
    rngimg = np.random.default_rng(1)
    bg = np.full((h, w, 3), (120, 130, 140), np.uint8)
    bg = cv2.add(bg, rngimg.integers(0, 40, (h, w, 3), dtype=np.uint8))
    deck = np.array([[-4, -4, 0], [L + 4, -4, 0], [L + 4, W + 4, 0], [-4, W + 4, 0]])
    cv2.fillPoly(bg, [cam.project(deck).astype(np.int32)], (175, 180, 185))
    water_poly = np.array([[-2, -1, 0], [L + 2, -1, 0], [L + 2, W + 1, 0], [-2, W + 1, 0]])
    wp = cam.project(water_poly).astype(np.int32)
    water_mask = np.zeros((h, w), np.uint8); cv2.fillPoly(water_mask, [wp], 255)
    water = np.zeros((h, w, 3), np.uint8); water[:] = (165, 160, 40)   # BGR turquoise
    # marquages : plots colorés sur le bord (dont jaunes), lignes de flotteurs
    for x, col in ((2, (40, 40, 220)), (6, (30, 210, 230)), (5, (60, 180, 60))):      # Granville : vert 5 m, jaune 6 m
        for xx in (x, L - x):
            for yy in (-1.4, W + 1.4):
                c = cam.project([xx, yy, 0.15]).astype(int)
                rr = max(3, int(cam.apparent_radius_px([xx, yy, 0.15], 0.15)))
                # cône : triangle posé sur la plage
                tri = np.array([[c[0], c[1] - 2 * rr], [c[0] - rr, c[1] + rr // 2], [c[0] + rr, c[1] + rr // 2]],
                               np.int32)
                cv2.fillPoly(bg, [tri], col)
    texture = [cv2.GaussianBlur(rngimg.normal(0, 1, (h // 4, w // 4)).astype(np.float32), (0, 0), 2)
               for _ in range(4)]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(out / "video.mp4"), fourcc, fps, size)
    order = list(players)
    for k in range(n):
        img = bg.copy()
        tex = texture[(k // 3) % 4] * (1 - (k % 3) / 3) + texture[((k // 3) + 1) % 4] * ((k % 3) / 3)
        tex = cv2.resize(tex, (w, h))
        wimg = np.clip(water.astype(np.float32) + tex[..., None] * np.array([18, 14, 8]), 0, 255).astype(np.uint8)
        img[water_mask > 0] = wimg[water_mask > 0]
        for x in (2, 5, 6, L / 2, L - 6, L - 5, L - 2):
            a, b = cam.project([[x, 0, 0], [x, -0.4, 0]]).astype(int)
            cv2.line(img, tuple(a), tuple(b), (230, 230, 230), 1)
        for gx in (0.0, L):  # buts
            p = cam.project([[gx, W / 2 - 1.5, 0], [gx, W / 2 - 1.5, 0.9], [gx, W / 2 + 1.5, 0.9],
                             [gx, W / 2 + 1.5, 0]]).astype(int)
            cv2.polylines(img, [p], False, (245, 245, 245), 2)
        # reflets parasites
        for _ in range(25):
            xy = [rng.uniform(0, L), rng.uniform(0, W), 0]
            c = cam.project(xy).astype(int)
            cv2.ellipse(img, tuple(c), (int(rng.integers(2, 6)), 1), 0, 0, 360, (250, 250, 250), -1)
        # joueuses de la plus éloignée à la plus proche
        vis = [q for q in order if present[q][k]]
        vis.sort(key=lambda q: -players[q]["path"][k][1])
        for q in vis:
            p = players[q]; xy = p["path"][k]
            Xc = np.r_[xy, CAP_Z]
            c = cam.project(Xc); r = float(cam.apparent_radius_px(Xc, CAP_R))
            body = cam.project(np.r_[xy, 0.0])
            ax = (int(r * 2.4), int(r * 1.2))
            cv2.ellipse(img, tuple(body.astype(int) + [0, int(r * 0.6)]), ax, 0, 0, 360, (50, 70, 95), -1)
            if rng.random() < 0.3:
                for _ in range(3):
                    s = body + rng.normal(0, r * 1.5, 2)
                    cv2.circle(img, tuple(s.astype(int)), max(1, int(r * 0.3)), (240, 245, 245), -1)
            col = {"A": (245, 245, 245), "B": (150, 50, 15), "GK": (40, 40, 210)}[p["cls"]]
            cv2.circle(img, tuple(np.round(c).astype(int)), max(2, int(round(r))), col, -1, cv2.LINE_AA)
            txtcol = (30, 30, 30) if p["cls"] == "A" else (255, 255, 255)
            fs = r / 14.0
            if r >= 4:
                txt = str(p["num"])
                (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, fs, max(1, int(r / 6)))
                cv2.putText(img, txt, (int(c[0] - tw / 2), int(c[1] + th / 2)), cv2.FONT_HERSHEY_SIMPLEX, fs,
                            txtcol, max(1, int(r / 6)), cv2.LINE_AA)
        if np.isfinite(ball[k, 0]):
            c = cam.project(ball[k]); r = float(cam.apparent_radius_px(ball[k], BALL_R))
            if state[k] == "vol" or rng.random() > 0.08:   # parfois masqué par une main
                cv2.circle(img, tuple(np.round(c).astype(int)), max(2, int(round(r))), (20, 210, 240), -1, cv2.LINE_AA)
        img = cv2.GaussianBlur(img, (3, 3), 0.6)
        vw.write(img)
    vw.release()

    # ---------------------------------------------------------------- calibration "cliquée"
    pts_pool = [[0, 0], [L, 0], [L, W], [0, W], [2, 0], [L - 2, 0], [5, W], [L - 5, W], [L / 2, 0], [L / 2, W],
                [5, 0], [6, 0], [2, W], [6, W]]
    img_pts = cam.project(np.c_[pts_pool, np.zeros(len(pts_pool))])
    inside = (img_pts[:, 0] > 5) & (img_pts[:, 0] < w - 5) & (img_pts[:, 1] > 5) & (img_pts[:, 1] < h - 5)
    pts_pool = [p for p, k in zip(pts_pool, inside) if k]
    img_pts = img_pts[inside]
    img_pts += rng.normal(0, 1.0, img_pts.shape)      # erreur de clic ~1 px
    json.dump({"image_size": list(size), "image_points": img_pts.tolist(), "pool_points": pts_pool},
              open(out / "calib_points.json", "w"), indent=1)
    cam.save(out / "camera_verite.json")
    truth = {"fps": fps, "n": n,
             "players": {q: {"team": p["team"], "cls": p["cls"], "num": int(p["num"]),
                             "path": np.round(p["path"], 3).tolist(), "present": present[q].astype(int).tolist()}
                         for q, p in players.items()},
             "ball": np.round(np.nan_to_num(ball, nan=-99), 3).tolist(), "state": state,
             "holder": holder, "events": events}
    json.dump(truth, open(out / "verite.json", "w"))
    print(f"OK : {n} images, {len(events)} événements ballon -> {out}")


if __name__ == "__main__":
    main()
