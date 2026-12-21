"""Rendus : vidéo annotée, cartes de chaleur, vue de dessus, export de la scène 3D."""
from __future__ import annotations

import json

import cv2
import numpy as np

COLORS = {"A": (255, 255, 255), "B": (230, 140, 40), "GK": (60, 60, 230), "ball": (0, 215, 255)}

_ASCII_MAP = str.maketrans({"·": "-", "•": "-", "°": "o", "–": "-", "—": "-", "’": "'", "‘": "'", "«": '"',
                            "»": '"', "\u00a0": " ", "\u202f": " ", "œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE",
                            "ß": "ss"})


def ascii_text(text) -> str:
    """Texte lisible par les polices Hershey d'OpenCV 4 (P2-622). `cv2.putText` d'OpenCV 4.x (version de
    production, `opencv-python-headless<5`) dessine « ?? » pour chaque caractère non ASCII : les titres des
    cartes de chaleur « Équipe · Nîmes » et « n°7 » devenaient « ??quipe ?? N??mes » et « n??7 ». On retire
    les accents (NFKD) et on remplace la ponctuation typographique ; ce qui reste hors ASCII devient « ? »."""
    import unicodedata
    s = unicodedata.normalize("NFKD", str(text).translate(_ASCII_MAP))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.encode("ascii", "replace").decode("ascii")


def _project_visible(cam, X, shape, margin=200):
    """Pixel d'un point 3D seulement s'il est devant la caméra et près de l'image (P1-194). Caméra mobile qui
    pivote : une joueuse de la trajectoire comblée peut être derrière la caméra de cette image ; la projeter
    donnait une étiquette en miroir (fausse joueuse à l'écran), voire des coordonnées énormes qui font échouer
    OpenCV et donc toute la vidéo annotée."""
    X = np.asarray(X, float)
    if (X @ cam.R.T + cam.t)[2] <= 0.1:
        return None
    u, v = cam.project(X)
    h, w = shape[:2]
    if not (np.isfinite(u) and np.isfinite(v)) or not (-margin <= u <= w + margin and -margin <= v <= h + margin):
        return None
    return float(u), float(v)


def draw_overlay(frame, f, players, ball2d, ball3d, state, cam, cfg, fps, trail=8):
    img = frame
    for pid, p in players.items():
        px = p["pix"][f]
        if not np.isfinite(px[0]):
            xy = p["traj_filled"][f]
            if not np.isfinite(xy[0]):
                continue
            px = _project_visible(cam, [xy[0], xy[1], cfg.cap_height_m], img.shape)
            if px is None:
                continue
            px = (*px, 10)
        u, v = int(px[0]), int(px[1])
        col = COLORS[p["cls"]]
        cv2.circle(img, (u, v), int(max(px[2] if np.isfinite(px[2]) else 9, 7)) + 3, col, 2)
        lab = ascii_text(p["label"])
        (tw, th), _ = cv2.getTextSize(lab, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(img, (u + 10, v - th - 4), (u + 14 + tw, v + 2), (40, 30, 20), -1)
        cv2.putText(img, lab, (u + 12, v - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1, cv2.LINE_AA)
    pts = [ball2d[k, :2] for k in range(max(0, f - trail), f + 1) if np.isfinite(ball2d[k, 0])]
    for a, b in zip(pts[:-1], pts[1:]):
        cv2.line(img, tuple(map(int, a)), tuple(map(int, b)), COLORS["ball"], 2)
    for p in pts:
        cv2.circle(img, tuple(map(int, p)), 3, COLORS["ball"], -1)
    z = ball3d[f, 2] if np.isfinite(ball3d[f, 2]) else None
    txt = ascii_text(f"t={f / fps:7.2f}s  ballon: {state[f]}" + (f"  z={z:.2f} m" if z is not None else ""))
    cv2.rectangle(img, (10, img.shape[0] - 34), (10 + 9 * len(txt), img.shape[0] - 8), (40, 30, 20), -1)
    cv2.putText(img, txt, (16, img.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1,
                cv2.LINE_AA)
    return img


def _fit_title(text, max_w, scale=0.55, min_scale=0.4):
    """Titre de carte tenant dans sa vignette (P2-623) : un long nom d'équipe débordait sur le titre de la vignette
    voisine. On réduit la police jusqu'à ``min_scale`` puis on tronque avec « ... »."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    while scale > min_scale and cv2.getTextSize(text, font, scale, 1)[0][0] > max_w:
        scale = round(scale - 0.05, 2)
    if cv2.getTextSize(text, font, scale, 1)[0][0] <= max_w:
        return text, scale
    while len(text) > 1 and cv2.getTextSize(text + "...", font, scale, 1)[0][0] > max_w:
        text = text[:-1]
    return text.rstrip() + "...", scale


def save_heatmaps(heatmaps, cfg, path_png, tile_w=300, cols=4):
    """Planche de cartes de chaleur (une par joueuse), dessinée avec OpenCV."""
    L, W = cfg.pool.length, cfg.pool.width
    tile_h = int(tile_w * W / L) + 28
    keys = list(heatmaps)
    rows = max(1, int(np.ceil(len(keys) / cols)))
    sheet = np.full((rows * tile_h, cols * tile_w, 3), 255, np.uint8)
    for k, name in enumerate(keys):
        H = heatmaps[name].astype(np.float32)
        r, c = divmod(k, cols)
        x0, y0 = c * tile_w, r * tile_h
        ph = tile_h - 28
        img = cv2.resize(H, (tile_w, ph), interpolation=cv2.INTER_LINEAR)
        img = cv2.GaussianBlur(img, (0, 0), tile_w / L * 0.9)
        img = img / img.max() if img.max() > 0 else img
        col = cv2.applyColorMap((img * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        col = cv2.flip(col, 0)          # Y vers le haut (bord opposé en haut)
        sheet[y0 + 24:y0 + 24 + ph, x0:x0 + tile_w] = col
        for x in (2, 5, 6, L / 2, L - 6, L - 5, L - 2):
            xp = x0 + int(x / L * tile_w)
            cv2.line(sheet, (xp, y0 + 24), (xp, y0 + 24 + ph - 1), (230, 230, 230), 1)
        cv2.rectangle(sheet, (x0, y0 + 24), (x0 + tile_w - 1, y0 + 24 + ph - 1), (200, 200, 200), 1)
        title, scale = _fit_title(ascii_text(name), tile_w - 12)
        cv2.putText(sheet, title, (x0 + 6, y0 + 18), cv2.FONT_HERSHEY_SIMPLEX, scale, (20, 30, 40), 1, cv2.LINE_AA)
    cv2.imwrite(str(path_png), sheet)


def export_scene3d(path, players, ball3d, state, events, cfg, fps, step=2, stats=None, t0=0.0):
    """JSON lisible par viewer3d.html : positions joueuses (Z = bonnet) et ballon 3D."""
    n = len(ball3d)
    frames = []
    for f in range(0, n, step):
        pl = []
        for pid, p in players.items():
            xy = p["traj_filled"][f]
            if p["present"][f] and np.isfinite(xy[0]):
                pl.append([pid, round(float(xy[0]), 2), round(float(xy[1]), 2)])
        b = ball3d[f]
        frames.append({"t": round(t0 + f / fps, 2), "p": pl,
                       "b": [round(float(v), 2) for v in b] if np.isfinite(b[0]) else None,
                       "s": str(state[f])})
    meta = {pid: {"label": p["label"], "team": p["team_name"], "cls": p["cls"]} for pid, p in players.items()}
    out = {"pool": {"length": cfg.pool.length, "width": cfg.pool.width, "goal_width": cfg.pool.goal_width,
                    "goal_height": cfg.pool.goal_height},
           "fps": fps / step, "players": meta, "frames": frames, "events": events, "stats": stats or []}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
