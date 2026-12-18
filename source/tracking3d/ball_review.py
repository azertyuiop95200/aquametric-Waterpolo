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
    det = Detector(track.camera_at(frame / fps), cfg)
    _, balls = det.detect_raw(img)
    sorter = ball_learn.load_sorter(ball_learn.choose_model(job_dir, ball_color))
    radii = [ball_learn.ball_radius(det.cam, cfg, b) for b in balls]
    ps = sorter.score(img, balls, radii) if (sorter is not None and balls) else [b.score for b in balls]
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
                    "best": c[0] if c and c[0]["p"] >= 0.7 else None, "autres": c[1:4]})
    return out


def sample_tracked(job_dir, video, cfg, n=6, seed=None):
    """Mode « suivi » : images au hasard de l'analyse terminée, avec la position du ballon retenue par le suivi
    complet (ballon.csv, repère terrain) reprojetée dans l'image. Mesure le résultat final, pas l'image seule."""
    import copy
    import csv
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    res = Path(job_dir) / "resultats" / "ballon.csv"
    rows = list(csv.DictReader(open(res, encoding="utf-8")))
    if not rows:
        return []
    seen = {a["frame"] for a in avis(job_dir)}
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(8 * n):
        if len(out) >= n:
            break
        r = rows[int(rng.integers(0, len(rows)))]
        fr = int(r["frame"])
        if fr in seen:
            continue
        seen.add(fr)
        t = float(r["t_s"])
        best = None
        if r.get("x_m"):
            X = np.array([float(r["x_m"]), float(r["y_m"]), float(r["z_m"] or 0.0)])
            uv = track.camera_at(t).project(X.reshape(1, 3)).reshape(-1)
            if np.all(np.isfinite(uv)):
                rad = float(track.camera_at(t).apparent_radius_px(X, cfg.ball_radius_m))
                etat = r.get("etat", "")
                if etat == "tenu" and not r.get("u_px"):
                    etat = f"tenu, pas vu : placé sur la joueuse {r.get('porteuse', '')}".strip()
                elif etat == "vol" and not r.get("u_px"):
                    etat = "vol, pas vu : position calculée par la trajectoire"
                best = {"u": float(uv[0]), "v": float(uv[1]), "r": max(3.0, 0.7 * rad), "p": 1.0, "etat": etat}
        out.append({"frame": fr, "t": round(t, 2), "w": 1920, "h": 1080, "best": best, "autres": [], "suivi": True})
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
    """Vignettes étiquetées à partir des avis. Sur chaque image vue : candidats du détecteur près du ballon
    cliqué (< 15 px) = ballon, loin (> 40 px) = pas ballon ; le point cliqué lui-même = ballon ; « faux » et
    « pas visible » : tous les candidats = pas ballon ; « bon » : le candidat montré = ballon."""
    import copy
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    X, y = [], []
    for a in avis(job_dir):
        img, fps, _ = _read(video, a["frame"], k1)
        if img is None:
            continue
        det = Detector(track.camera_at(a["frame"] / fps), cfg)
        _, balls = det.detect_raw(img)
        verdict, c = a["verdict"], a.get("candidat") or {}
        click = (float(a["u"]), float(a["v"])) if verdict == "ici" and a.get("u") is not None else None
        shown = (float(c["u"]), float(c["v"])) if c else None
        for b in balls:
            r = ball_learn.ball_radius(det.cam, cfg, b)
            if click is not None:
                dd = float(np.hypot(b.u - click[0], b.v - click[1]))
                lab = 1 if dd < 15 else (0 if dd > 40 else -1)
            elif verdict == "bon" and shown is not None:
                # autres panneaux du même ballon : proches -> ballon ; un peu plus loin -> ignorés ; loin -> pas ballon
                dd = float(np.hypot(b.u - shown[0], b.v - shown[1]))
                rb = float(c.get("r") or default_r)
                lab = 1 if dd < max(8.0, rb) else (-1 if dd < max(25.0, 2.5 * rb) else 0)
            elif verdict == "bon":
                lab = -1
            else:
                lab = 0
            pt = ball_learn._patch(img, b.u, b.v, r) if lab >= 0 else None
            if pt is not None:
                X.append(pt); y.append(lab)
        if click is not None:
            Xc = det.cam.backproject_to_height(list(click), cfg.hand_height_m)
            try:
                r = 0.7 * float(det.cam.apparent_radius_px(Xc, cfg.ball_radius_m))
            except Exception:  # noqa: BLE001
                r = default_r
            pt = ball_learn._patch(img, click[0], click[1], r if np.isfinite(r) and r > 1 else default_r)
            if pt is not None:
                X.append(pt); y.append(1)
        if verdict == "bon" and shown is not None:
            pt = ball_learn._patch(img, shown[0], shown[1], float(c.get("r") or default_r))
            if pt is not None:
                X.append(pt); y.append(1)
    return np.array(X, np.uint8).reshape(-1, ball_learn.PATCH, ball_learn.PATCH, 3), np.array(y, np.int8)


def summary(job_dirs, mode=None, since=None):
    tot = {"bon": 0, "faux": 0, "ici": 0, "invisible": 0, "rien_bon": 0}
    for d in job_dirs:
        for a in avis(d):
            if mode and (a.get("mode") or "image") != mode:
                continue
            if since and a.get("quand", "") < since:
                continue
            k = a["verdict"]
            if k == "invisible" and not a.get("candidat"):
                k = "rien_bon"                         # pas de candidat et pas de ballon : bonne réponse
            tot[k] = tot.get(k, 0) + 1
    n = sum(tot.values())
    ok = tot["bon"] + tot["rien_bon"]
    return {**tot, "total": n, "justes_pct": round(100 * ok / n, 1) if n else None}


def diagnose(job_dir, video, cfg, ball_color="jaune", essai=None):
    """Pour chaque avis « ici » / « faux » : qu'avait le détecteur près du vrai ballon ? (candidat brut présent
    mais mal noté par le tri, ou aucun candidat : couleur, taille ou masque d'eau). Renvoie aussi des vignettes
    96×96 centrées sur le clic et sur le candidat refusé, pour une planche."""
    import copy
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    sorter = ball_learn.load_sorter(ball_learn.choose_model(job_dir, ball_color))
    if essai:                                      # essai d'une autre couleur de ballon, sans tri appris
        from .colors import BALL_COLORS
        from .config import ColorRange
        cfg.ball = ColorRange(BALL_COLORS[essai])
        sorter = None
    rows, tiles = [], []
    for a in avis(job_dir):
        img, fps, _ = _read(video, a["frame"], k1)
        if img is None:
            continue
        det = Detector(track.camera_at(a["frame"] / fps), cfg)
        _, balls = det.detect_raw(img)
        radii = [ball_learn.ball_radius(det.cam, cfg, b) for b in balls]
        ps = sorter.score(img, balls, radii) if (sorter is not None and balls) else [b.score for b in balls]
        row = {"frame": a["frame"], "verdict": a["verdict"], "candidat": a.get("candidat"), "n_cand": len(balls)}
        if a["verdict"] == "ici" and a.get("u") is not None:
            u, v = float(a["u"]), float(a["v"])
            near = sorted(((float(np.hypot(b.u - u, b.v - v)), float(p), float(b.r_px)) for b, p in zip(balls, ps)))
            row["plus_proche_px"] = round(near[0][0], 1) if near else None
            row["p_plus_proche"] = round(near[0][1], 3) if near else None
            row["r_plus_proche"] = round(near[0][2], 1) if near else None
            # couleur au clic : médiane HSV d'un disque de 4 px
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            yy, xx = np.ogrid[:img.shape[0], :img.shape[1]]
            m = (yy - v) ** 2 + (xx - u) ** 2 <= 16
            row["hsv_clic"] = [int(x) for x in np.median(hsv[m], axis=0)] if m.any() else None
            # dans l'eau / volume ?
            iv, iu = int(round(v)), int(round(u))
            if 0 <= iv < img.shape[0] and 0 <= iu < img.shape[1]:
                row["dans_volume"] = bool(det.volume_mask[iv, iu])
                row["dans_eau"] = bool(det.water_mask[iv, iu])
            tiles.append(_tile(img, u, v, (0, 255, 0)))
        if a.get("candidat"):
            c = a["candidat"]
            tiles.append(_tile(img, c["u"], c["v"], (0, 0, 255)))
        rows.append(row)
    return rows, tiles


def _tile(img, u, v, col, z=48):
    x0, y0 = int(u) - z, int(v) - z
    t = np.zeros((2 * z, 2 * z, 3), np.uint8)
    xs0, ys0 = max(0, x0), max(0, y0)
    xs1, ys1 = min(img.shape[1], x0 + 2 * z), min(img.shape[0], y0 + 2 * z)
    if xs1 > xs0 and ys1 > ys0:
        t[ys0 - y0:ys1 - y0, xs0 - x0:xs1 - x0] = img[ys0:ys1, xs0:xs1]
    t = cv2.resize(t, (192, 192), interpolation=cv2.INTER_NEAREST)
    cv2.rectangle(t, (0, 0), (191, 191), col, 3)
    return t


def montage(tiles, per_row=8):
    if not tiles:
        return None
    blank = np.zeros_like(tiles[0])
    rows = [np.hstack(tiles[i:i + per_row] + [blank] * (per_row - len(tiles[i:i + per_row])))
            for i in range(0, len(tiles), per_row)]
    ok, buf = cv2.imencode(".jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes() if ok else None


# ---------------------------------------------------------------------------------------------------------------
# Planches d'étiquetage : plusieurs images, chacune réduite à ses candidats ballon numérotés (vignettes avec un peu
# de contexte). Un relecteur (personne ou Claude) désigne le numéro du ballon par ligne, ou « aucun ». Bien plus
# rapide qu'une image entière, et c'est exactement le choix que doit apprendre le tri.
# ---------------------------------------------------------------------------------------------------------------
TILE = 112


def _tile_ctx(img, u, v, half):
    half = int(max(20, half))
    x0, y0 = int(u) - half, int(v) - half
    H, W = img.shape[:2]
    t = np.zeros((2 * half, 2 * half, 3), np.uint8)
    xs0, ys0, xs1, ys1 = max(0, x0), max(0, y0), min(W, x0 + 2 * half), min(H, y0 + 2 * half)
    if xs1 > xs0 and ys1 > ys0:
        t[ys0 - y0:ys1 - y0, xs0 - x0:xs1 - x0] = img[ys0:ys1, xs0:xs1]
    t = cv2.resize(t, (TILE, TILE), interpolation=cv2.INTER_CUBIC)
    c = TILE // 2
    cv2.line(t, (c - 14, c), (c - 8, c), (0, 255, 255), 1)
    cv2.line(t, (c + 8, c), (c + 14, c), (0, 255, 255), 1)
    cv2.line(t, (c, c - 14), (c, c - 8), (0, 255, 255), 1)
    cv2.line(t, (c, c + 8), (c, c + 14), (0, 255, 255), 1)
    return t


def make_board(job_dir, video, cfg, n_frames=6, k=10, seed=None, ball_color="jaune"):
    """Planche JPEG + description (images, candidats) : lignes A, B, C… = images ; cases 0…k-1 = candidats triés
    par note décroissante. Une vue réduite de l'image entière (avec les cases repérées) ouvre chaque ligne."""
    import copy
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    _, fps, total = _read(video, 0, k1)
    sorter = ball_learn.load_sorter(ball_learn.choose_model(job_dir, ball_color))
    seen = {a["frame"] for a in avis(job_dir)}
    rng = np.random.default_rng(seed)
    rows, meta = [], []
    tries = 0
    while len(meta) < n_frames and tries < 6 * n_frames:
        tries += 1
        fr = int(rng.integers(0, max(1, total - 1)))
        if fr in seen:
            continue
        seen.add(fr)
        img, _, _ = _read(video, fr, k1)
        if img is None:
            continue
        det = Detector(track.camera_at(fr / fps), cfg)
        _, balls = det.detect_raw(img)
        if not balls:
            continue
        radii = [ball_learn.ball_radius(det.cam, cfg, b) for b in balls]
        ps = sorter.score(img, balls, radii) if sorter is not None else [b.score for b in balls]
        order = np.argsort(-np.asarray(ps))[:k]
        cands = [{"u": float(balls[i].u), "v": float(balls[i].v), "r": float(radii[i]), "p": round(float(ps[i]), 3)}
                 for i in order]
        # vue d'ensemble : image réduite avec les numéros des candidats
        ov_w = 2 * TILE * 2
        s = ov_w / img.shape[1]
        ov = cv2.resize(img, (ov_w, int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        for j, c in enumerate(cands):
            cv2.putText(ov, str(j), (int(c["u"] * s) - 4, int(c["v"] * s) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                        (0, 255, 255), 1, cv2.LINE_AA)
        ov = cv2.resize(ov, (ov_w, TILE), interpolation=cv2.INTER_AREA) if ov.shape[0] != TILE else ov
        tiles = []
        for j, c in enumerate(cands):
            t = _tile_ctx(img, c["u"], c["v"], 2.6 * c["r"])
            cv2.rectangle(t, (0, 0), (22, 16), (0, 0, 0), -1)
            cv2.putText(t, str(j), (3, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(t)
        tiles += [np.zeros((TILE, TILE, 3), np.uint8)] * (k - len(tiles))
        lab = np.zeros((TILE, 28, 3), np.uint8)
        cv2.putText(lab, "ABCDEFGHIJ"[len(meta)], (5, TILE // 2 + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        rows.append(np.hstack([lab, ov] + tiles))
        meta.append({"frame": fr, "t": round(fr / fps, 2), "candidats": cands})
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return (buf.tobytes() if ok else None), meta


def record_board(job_dir, meta, choices, source="claude"):
    """choices[i] : numéro du candidat qui est le ballon sur la ligne i, None = aucun candidat n'est le ballon,
    "?" = incertain (ignoré)."""
    n = 0
    for m, c in zip(meta, choices):
        if c == "?" or c == "":
            continue
        if c is None or c == "-":
            record(job_dir, {"frame": m["frame"], "verdict": "faux", "candidat": None, "mode": source})
        else:
            cand = m["candidats"][int(c)]
            record(job_dir, {"frame": m["frame"], "verdict": "bon", "candidat": cand, "mode": source})
        n += 1
    return n


def make_track_board(job_dir, video, cfg, n_frames=8, seed=None):
    """Planche de contrôle du ballon SUIVI (analyse complète) : par ligne, la vue d'ensemble et deux zooms
    (contexte large et serré) autour de la position retenue, avec l'état (tenu, vol, libre, estimé)."""
    import copy
    rows_meta = sample_tracked(job_dir, video, copy.deepcopy(cfg), n=n_frames, seed=seed)
    _, k1, _ = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    rows, meta = [], []
    for m in rows_meta:
        img, _, _ = _read(video, m["frame"], k1)
        if img is None:
            continue
        ov_w = 4 * TILE
        s = ov_w / img.shape[1]
        ov = cv2.resize(img, (ov_w, int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        b = m["best"]
        if b:
            cv2.circle(ov, (int(b["u"] * s), int(b["v"] * s)), 7, (0, 140, 255), 2, cv2.LINE_AA)
            big = _tile_ctx(img, b["u"], b["v"], 110)
            big = cv2.resize(big, (2 * TILE, 2 * TILE), interpolation=cv2.INTER_CUBIC)
            cv2.circle(big, (TILE, TILE), 18, (0, 140, 255), 1, cv2.LINE_AA)
            small = cv2.resize(_tile_ctx(img, b["u"], b["v"], 40), (2 * TILE, 2 * TILE), interpolation=cv2.INTER_CUBIC)
            txt = b.get("etat", "")
        else:
            big = small = np.zeros((2 * TILE, 2 * TILE, 3), np.uint8)
            txt = "aucun ballon suivi"
        ov = cv2.resize(ov, (ov_w, 2 * TILE), interpolation=cv2.INTER_AREA)
        row = np.hstack([ov, big, small])
        cv2.rectangle(row, (0, 0), (row.shape[1], 18), (0, 0, 0), -1)
        cv2.putText(row, f"{'ABCDEFGHIJ'[len(meta)]}  t={m['t']:.1f}s  {txt}"[:110], (4, 13),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        rows.append(row)
        meta.append(m)
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return (buf.tobytes() if ok else None), meta


class _KeepAll:
    """Tri des bonnets neutre : garde tous les candidats avec leur couleur (planches d'étiquetage)."""

    def classify(self, img, dets):
        return [(d.cls, 1.0) for d in dets]


def make_cap_board(job_dir, video, cfg, n_frames=5, k=12, seed=None, current=False, only=None):
    """Planche d'étiquetage des bonnets : lignes = images, cases = candidats (lettre = couleur détectée, ou
    décision du tri appris si current=True). Le relecteur donne pour chaque case A / B / G / - / ?."""
    import copy
    from . import cap_learn
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    _, fps, total = _read(video, 0, k1)
    rng = np.random.default_rng(seed)
    seen = {a["frame"] for a in cap_learn.avis(job_dir)}
    rows, meta = [], []
    tries = 0
    while len(meta) < n_frames and tries < 6 * n_frames:
        tries += 1
        fr = int(rng.integers(0, max(1, total - 1)))
        if fr in seen:
            continue
        seen.add(fr)
        img, _, _ = _read(video, fr, k1)
        if img is None:
            continue
        det = Detector(track.camera_at(fr / fps), cfg)
        det.cap_sorter = cap_learn.load_sorter(job_dir) if current else _KeepAll()
        caps, _ = det.detect_raw(img)
        caps = [d for d in caps if d.cls in ((only,) if only else ("A", "B", "GK"))]
        if not caps:
            continue
        rng.shuffle(caps)
        caps = caps[:k]
        cands = [{"u": float(d.u), "v": float(d.v), "r": float(d.r_px), "det": d.cls} for d in caps]
        ov_w = 2 * TILE * 2
        s = ov_w / img.shape[1]
        ov = cv2.resize(img, (ov_w, int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        for j, c in enumerate(cands):
            cv2.putText(ov, str(j), (int(c["u"] * s) - 4, int(c["v"] * s) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                        (0, 255, 255), 1, cv2.LINE_AA)
        ov = cv2.resize(ov, (ov_w, TILE), interpolation=cv2.INTER_AREA)
        tiles = []
        for j, c in enumerate(cands):
            t = _tile_ctx(img, c["u"], c["v"], max(16.0, 3.0 * c["r"]))
            cv2.rectangle(t, (0, 0), (40, 16), (0, 0, 0), -1)
            cv2.putText(t, f"{j}{c['det'][0]}", (3, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(t)
        tiles += [np.zeros((TILE, TILE, 3), np.uint8)] * (k - len(tiles))
        lab = np.zeros((TILE, 28, 3), np.uint8)
        cv2.putText(lab, "ABCDEFGHIJ"[len(meta)], (5, TILE // 2 + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        rows.append(np.hstack([lab, ov] + tiles))
        meta.append({"frame": fr, "t": round(fr / fps, 2), "candidats": cands})
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return (buf.tobytes() if ok else None), meta


def record_cap_board(job_dir, meta, labels, source="claude"):
    """labels[i] : chaîne d'une lettre par case (A, B, G, -, ?), ex. « AB-A?G »."""
    from . import cap_learn
    rows = []
    for m, lab in zip(meta, labels):
        for c, ch in zip(m["candidats"], str(lab or "")):
            ch = ch.upper()
            if ch == "?":
                continue
            l_ = {"A": "A", "B": "B", "G": "GK", "-": "-"}.get(ch)
            if l_:
                rows.append({"frame": m["frame"], "u": c["u"], "v": c["v"], "r": c["r"], "det": c["det"],
                             "label": l_, "source": source})
    return cap_learn.record(job_dir, rows)


def make_players_board(job_dir, video, cfg, n_frames=4, seed=None):
    """Planche de contrôle des joueuses SUIVIES (analyse complète) : chaque ligne = une image entière (1280 px),
    chaque joueuse de trajectoires.csv reprojetée (cercle blanc = équipe A, noir = équipe B, rouge = gardienne)
    avec son étiquette. Sert à compter justes / fausses / manquées à l'œil."""
    import copy
    import csv as _csv
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    res = Path(job_dir) / "resultats" / "trajectoires.csv"
    by = {}
    with open(res, encoding="utf-8") as f:
        for r in _csv.DictReader(f):
            by.setdefault(int(r["frame"]), []).append(r)
    frames = sorted(by)
    rng = np.random.default_rng(seed)
    pick = sorted(rng.choice(frames, size=min(n_frames, len(frames)), replace=False)) if frames else []
    rows, meta = [], []
    team_a = cfg.team_a.name
    for fr in pick:
        img, fps, _ = _read(video, int(fr), k1)
        if img is None:
            continue
        cam = track.camera_at(fr / fps)
        s = 1280 / img.shape[1]
        v = cv2.resize(img, (1280, int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        for r in by[fr]:
            X = np.array([[float(r["x_m"]), float(r["y_m"]), cfg.cap_height_m]])
            uv = cam.project(X).reshape(-1)
            if not np.all(np.isfinite(uv)):
                continue
            u, vv = int(uv[0] * s), int(uv[1] * s)
            gk = "GK" in (r.get("joueuse") or "") or "gard" in (r.get("joueuse") or "").lower()
            col = (0, 0, 255) if gk else ((255, 255, 255) if r["equipe"] == team_a else (20, 20, 20))
            cv2.circle(v, (u, vv), 11, col, 2, cv2.LINE_AA)
            cv2.putText(v, (r.get("joueuse") or "")[:6], (u + 10, vv - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1,
                        cv2.LINE_AA)
        cv2.rectangle(v, (0, 0), (160, 18), (0, 0, 0), -1)
        cv2.putText(v, f"{'ABCDEFGH'[len(meta)]}  t={fr / fps:.1f}s", (4, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
        rows.append(v)
        meta.append({"frame": int(fr), "n": len(by[fr])})
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return (buf.tobytes() if ok else None), meta


def make_number_board(job_dir, video, cfg, n_frames=4, k=10, seed=None, min_r=6.0):
    """Planche de lecture des numéros : bonnets retenus par le tri appris, zoom serré (lettre d'équipe en coin).
    Le relecteur donne par case le numéro lu, « - » (pas un bonnet) ou « ? » (illisible)."""
    import copy
    from . import cap_learn
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    _, fps, total = _read(video, 0, k1)
    rng = np.random.default_rng(seed)
    rows, meta = [], []
    tries = 0
    big = 128
    while len(meta) < n_frames and tries < 8 * n_frames:
        tries += 1
        fr = int(rng.integers(0, max(1, total - 1)))
        img, _, _ = _read(video, fr, k1)
        if img is None:
            continue
        det = Detector(track.camera_at(fr / fps), cfg)
        det.cap_sorter = cap_learn.load_sorter(job_dir)
        caps, _ = det.detect_raw(img)
        caps = sorted([d for d in caps if d.cls in ("A", "B", "GK") and d.r_px >= min_r], key=lambda d: -d.r_px)[:k]
        if not caps:
            continue
        cands = [{"u": float(d.u), "v": float(d.v), "r": float(d.r_px), "det": d.cls} for d in caps]
        tiles = []
        for j, c in enumerate(cands):
            t = _tile_ctx(img, c["u"], c["v"], max(10.0, 1.7 * c["r"]))
            t = cv2.resize(t, (big, big), interpolation=cv2.INTER_CUBIC)
            cv2.rectangle(t, (0, 0), (34, 16), (0, 0, 0), -1)
            cv2.putText(t, f"{j}{c['det'][0]}", (3, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(t)
        tiles += [np.zeros((big, big, 3), np.uint8)] * (k - len(tiles))
        lab = np.zeros((big, 28, 3), np.uint8)
        cv2.putText(lab, "ABCDEFGHIJ"[len(meta)], (5, big // 2 + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        rows.append(np.hstack([lab] + tiles))
        meta.append({"frame": fr, "t": round(fr / fps, 2), "candidats": cands})
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return (buf.tobytes() if ok else None), meta


def record_number_board(job_dir, meta, rows, source="claude"):
    """rows[i] : liste de jetons par case : « 7 », « 12 », « - » (pas un bonnet), « ? » (illisible)."""
    import json as _json
    import time as _time
    out = []
    for m, toks in zip(meta, rows):
        for c, tok in zip(m["candidats"], toks or []):
            tok = str(tok).strip()
            if tok in ("", "?"):
                lab = "?"
            elif tok == "-":
                lab = "-"
            elif tok.isdigit() and 0 < int(tok) < 30:
                lab = int(tok)
            else:
                continue
            out.append({"frame": m["frame"], "u": c["u"], "v": c["v"], "r": c["r"], "equipe": c["det"], "numero": lab,
                        "source": source, "quand": _time.strftime("%Y-%m-%d %H:%M:%S")})
    with open(Path(job_dir) / "numeros_avis.jsonl", "a", encoding="utf-8") as f:
        for r in out:
            f.write(_json.dumps(r, ensure_ascii=False) + "\n")
    return len(out)


class _Spy:
    """Tri des bonnets qui mémorise ses décisions (planche d'audit de détection)."""

    def __init__(self, inner):
        self.inner, self.seen = inner, []
        self.gen = getattr(inner, "gen", 1)

    def classify(self, img, dets):
        out = self.inner.classify(img, dets) if self.inner is not None else [(d.cls, 1.0) for d in dets]
        self.seen += list(zip(dets, out))
        return out


def make_detection_board(job_dir, video, cfg, n_frames=3, seed=None):
    """R44 : audit de la reconnaissance des joueuses, image entière. Pour chaque image :
    point gris = candidat couleur rejeté par le tri appris, cercle = bonnet retenu (blanc A, noir B, rouge
    gardienne), carré jaune = joueuse présente dans trajectoires.csv (après suivi et effectif).
    Le relecteur compte les joueuses visibles, celles retenues et celles suivies."""
    import copy
    import csv as _csv
    from . import cap_learn
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    res = Path(job_dir) / "resultats" / "trajectoires.csv"
    by = {}
    if res.exists():
        with open(res, encoding="utf-8") as f:
            for r in _csv.DictReader(f):
                by.setdefault(int(r["frame"]), []).append(r)
    frames = sorted(by)
    rng = np.random.default_rng(seed)
    pick = sorted(rng.choice(frames, size=min(n_frames, len(frames)), replace=False)) if frames else []
    rows, meta = [], []
    sorter = cap_learn.load_sorter(job_dir)
    for fr in pick:
        img, fps, _ = _read(video, int(fr), k1)
        if img is None:
            continue
        cam = track.camera_at(fr / fps)
        det = Detector(cam, cfg)
        spy = _Spy(sorter)
        det.cap_sorter = spy
        dets, _ = det.detect_raw(img)
        s = 1280 / img.shape[1]
        v = cv2.resize(img, (1280, int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        for d, (c, p) in spy.seen:
            if c is None:
                cv2.circle(v, (int(d.u * s), int(d.v * s)), 3, (160, 160, 160), -1, cv2.LINE_AA)
        for d in dets:
            col = (0, 0, 255) if d.cls == "GK" else ((255, 255, 255) if d.cls == "A" else (20, 20, 20))
            cv2.circle(v, (int(d.u * s), int(d.v * s)), max(6, int(d.r_px * s * 1.3)), col, 2, cv2.LINE_AA)
        for r in by.get(fr, []):
            uv = cam.project(np.array([[float(r["x_m"]), float(r["y_m"]), cfg.cap_height_m]])).reshape(-1)
            if np.all(np.isfinite(uv)):
                u, vv = int(uv[0] * s), int(uv[1] * s)
                cv2.rectangle(v, (u - 14, vv - 14), (u + 14, vv + 14), (0, 230, 255), 1, cv2.LINE_AA)
        cv2.rectangle(v, (0, 0), (420, 18), (0, 0, 0), -1)
        nA = sum(d.cls == "A" for d in dets); nB = sum(d.cls == "B" for d in dets); nG = sum(d.cls == "GK" for d in dets)
        cv2.putText(v, f"{'ABCDEFGH'[len(meta)]} t={fr / fps:.1f}s  ret A{nA} B{nB} G{nG}  rejet {sum(c is None for _, (c, _) in spy.seen)}"
                       f"  suivies {len(by.get(fr, []))}", (4, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
        rows.append(v)
        meta.append({"frame": int(fr), "retenus": {"A": nA, "B": nB, "GK": nG}, "suivies": len(by.get(fr, [])),
                     "candidats": [{"u": float(d.u), "v": float(d.v), "r": float(d.r_px), "couleur": d.cls,
                                    "tri": c, "p": round(float(p), 3)} for d, (c, p) in spy.seen]})
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return (buf.tobytes() if ok else None), meta


def export_frames(job_dir, video, cfg, out_dir, n=6, seed=None, prefix="ex", forced=None):
    """R44 : images entières du quart-temps pour mettre au point la détection hors du PC : image (JPEG),
    masque de l'eau des bonnets, carte du rayon attendu d'un bonnet (px, grille de 16 px) et détections
    actuelles. Un fichier .npz par image."""
    import copy
    import csv as _csv
    from . import cap_learn
    from .detect import Detector
    track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    res = Path(job_dir) / "resultats" / "trajectoires.csv"
    frames = set()
    if res.exists():
        with open(res, encoding="utf-8") as f:
            for r in _csv.DictReader(f):
                frames.add(int(r["frame"]))
    frames = sorted(frames)
    rng = np.random.default_rng(seed)
    pick = sorted(rng.choice(frames, size=min(n, len(frames)), replace=False)) if frames else []
    if forced is not None:
        pick = sorted(set(int(f) for f in forced))
    sorter = cap_learn.load_sorter(job_dir)
    names = []
    for fr in pick:
        img, fps, _ = _read(video, int(fr), k1)
        if img is None:
            continue
        cam = track.camera_at(fr / fps)
        det = Detector(cam, cfg)
        spy = _Spy(sorter)
        det.cap_sorter = spy
        dets, _ = det.detect_raw(img)
        H, W = img.shape[:2]
        g = 16
        rmap = np.full((H // g + 1, W // g + 1), np.nan, np.float32)
        for i in range(rmap.shape[0]):
            for j in range(rmap.shape[1]):
                X = cam.backproject_to_height([j * g, i * g], cfg.cap_height_m)
                if np.all(np.isfinite(X)) and -2 <= X[0] <= cfg.pool.length + 2 and -2 <= X[1] <= cfg.pool.width + 2:
                    rmap[i, j] = float(cam.apparent_radius_px(X, cfg.cap_radius_m))
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        ok2, wpng = cv2.imencode(".png", det.cap_mask)
        cand = np.array([[d.u, d.v, d.r_px, {"A": 0, "B": 1, "GK": 2}.get(d.cls, 3),
                          -1 if c is None else {"A": 0, "B": 1, "GK": 2}[c], p] for d, (c, p) in spy.seen], np.float32)
        name = f"{prefix}_{int(fr)}"
        np.savez_compressed(Path(out_dir) / f"{name}.npz", jpg=np.frombuffer(jpg.tobytes(), np.uint8),
                            water=np.frombuffer(wpng.tobytes(), np.uint8), rmap=rmap, grid=g, cand=cand,
                            frame=int(fr), t=fr / fps)
        names.append(name)
    return names
