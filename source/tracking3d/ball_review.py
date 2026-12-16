"""Vérification du ballon à la main, en quelques clics (page « Vérifier le ballon »).

On montre des images prises au hasard dans le quart-temps, avec le candidat que le détecteur retient (cercle). La
personne répond : bon / pas le ballon / le ballon est ici (clic) / ballon pas visible. Les avis sont gardés dans
le dossier du fichier (ballon_avis.jsonl) ; ils servent à mesurer le détecteur (taux de bonnes réponses) et à
réentraîner le tri appris (ball_learn.train(manual=...)), où ils pèsent plus que les étiquettes automatiques.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import cv2
import numpy as np

from . import ball_learn

VIEW_W = 1280


def _read(video, frame, k1):
    from .video import open_video
    from .world_fit import undistort_image
    cap = open_video(video)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame))
    ok, img = cap.read()
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.release()
    if not ok:
        return None, fps, n
    return undistort_image(img, k1), fps, n


def avis(job_dir):
    f = Path(job_dir) / "ballon_avis.jsonl"
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def record(job_dir, entry):
    entry = dict(entry, quand=time.strftime("%Y-%m-%d %H:%M:%S"))
    with open(Path(job_dir) / "ballon_avis.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def candidates(job_dir, video, cfg, frame, ball_color="jaune"):
    """Candidats ballon d'une image, notés comme pendant l'analyse (tri appris si disponible)."""
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, cfg)
    img, fps, _ = _read(video, frame, k1)
    if img is None:
        return None, []
    _, balls = Detector(track.camera_at(frame / fps), cfg).detect_raw(img)
    sorter = ball_learn.load_sorter(ball_learn.choose_model(job_dir, ball_color))
    ps = sorter.score(img, balls) if (sorter is not None and balls) else [b.score for b in balls]
    cands = sorted(({"u": float(b.u), "v": float(b.v), "r": float(b.r_px), "p": round(float(p), 3)}
                    for b, p in zip(balls, ps)), key=lambda c: -c["p"])
    return img, cands


def sample(job_dir, video, cfg, n=6, seed=None, ball_color="jaune"):
    """n images au hasard (réparties dans le fichier, pas déjà vues), avec le meilleur candidat de chacune."""
    import copy
    _, k1, _ = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    _, fps, total = _read(video, 0, k1)
    seen = {a["frame"] for a in avis(job_dir)}
    rng = np.random.default_rng(seed)
    out = []
    tries = 0
    while len(out) < n and tries < 4 * n:
        tries += 1
        fr = int(rng.integers(0, max(1, total - 1)))
        if fr in seen:
            continue
        seen.add(fr)
        img, c = candidates(job_dir, video, copy.deepcopy(cfg), fr, ball_color)
        if img is None:
            continue
        out.append({"frame": fr, "t": round(fr / fps, 2), "w": img.shape[1], "h": img.shape[0],
                    "best": c[0] if c and c[0]["p"] >= 0.35 else None, "autres": c[1:4]})
    return out


def picture(job_dir, video, cfg, frame, u=None, v=None, r=None):
    """JPEG de l'image (largeur 1280) avec le candidat entouré et un zoom ×3 en haut à droite."""
    _, k1, _ = ball_learn.job_context(job_dir, cfg)
    img, _, _ = _read(video, frame, k1)
    if img is None:
        return None
    s = VIEW_W / img.shape[1]
    view = cv2.resize(img, (VIEW_W, int(round(img.shape[0] * s))), interpolation=cv2.INTER_AREA)
    if u is not None and v is not None:
        rr = max(10, int((r or 6) * s * 2.2))
        cv2.circle(view, (int(u * s), int(v * s)), rr, (0, 140, 255), 2, cv2.LINE_AA)
        z = 60                                            # zoom : 120 px de l'image d'origine -> 360 px
        x0, y0 = int(u) - z, int(v) - z
        crop = np.zeros((2 * z, 2 * z, 3), np.uint8)
        xs0, ys0 = max(0, x0), max(0, y0)
        xs1, ys1 = min(img.shape[1], x0 + 2 * z), min(img.shape[0], y0 + 2 * z)
        if xs1 > xs0 and ys1 > ys0:
            crop[ys0 - y0:ys1 - y0, xs0 - x0:xs1 - x0] = img[ys0:ys1, xs0:xs1]
        crop = cv2.resize(crop, (360, 360), interpolation=cv2.INTER_NEAREST)
        cv2.circle(crop, (180, 180), int(max(8, (r or 6) * 3 * 1.6)), (0, 140, 255), 2, cv2.LINE_AA)
        cv2.rectangle(crop, (0, 0), (359, 359), (255, 255, 255), 2)
        view[8:368, VIEW_W - 368:VIEW_W - 8] = crop
    ok, buf = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return buf.tobytes() if ok else None


def manual_set(job_dir, video, cfg, default_r=6.0):
    """Vignettes étiquetées à partir des avis : bon -> ballon ; faux / pas visible -> pas ballon ; « ici » ->
    le candidat est faux ET le point cliqué est le ballon."""
    track, k1, _ = ball_learn.job_context(job_dir, cfg)
    X, y = [], []
    for a in avis(job_dir):
        img, _, _ = _read(video, a["frame"], k1)
        if img is None:
            continue
        c = a.get("candidat") or {}
        r = float(c.get("r") or default_r)
        if c:
            pt = ball_learn._patch(img, c["u"], c["v"], r)
            if pt is not None:
                X.append(pt); y.append(1 if a["verdict"] == "bon" else 0)
        if a["verdict"] == "ici" and a.get("u") is not None:
            pt = ball_learn._patch(img, a["u"], a["v"], r)
            if pt is not None:
                X.append(pt); y.append(1)
    return np.array(X, np.uint8).reshape(-1, ball_learn.PATCH, ball_learn.PATCH, 3), np.array(y, np.int8)


def summary(job_dirs):
    tot = {"bon": 0, "faux": 0, "ici": 0, "invisible": 0, "rien_bon": 0}
    for d in job_dirs:
        for a in avis(d):
            k = a["verdict"]
            if k == "invisible" and not a.get("candidat"):
                k = "rien_bon"                         # pas de candidat et pas de ballon : bonne réponse
            tot[k] = tot.get(k, 0) + 1
    n = sum(tot.values())
    ok = tot["bon"] + tot["rien_bon"]
    return {**tot, "total": n, "justes_pct": round(100 * ok / n, 1) if n else None}
