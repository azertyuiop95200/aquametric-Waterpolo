"""R42 : numéros de bonnet par la méthode « suivre la joueuse, lire le numéro quand il est visible ».

1. Pour chaque joueuse suivie (piste de trajectoires.csv), on découpe son bonnet à plusieurs moments de sa vie
   (reprojection de sa position, rayon apparent du bonnet).
2. Un relecteur (Claude ou une personne) lit le numéro sur la planche de la joueuse, là où il est visible : la
   lecture vaut pour toute la piste.
3. Ces vignettes, étiquetées par piste, entraînent un lecteur appris (équipe + numéro) ; sur une nouvelle piste,
   on moyenne ses avis sur tous les passages : le numéro est attribué quand il est assez sûr, puis gardé pour
   toute la suite du suivi.
"""
from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import cv2
import numpy as np

from . import ball_learn
from .ball_learn import BallClassifier, features


def player_rows(job_dir):
    """Positions OBSERVÉES de chaque joueuse (pas les trous comblés) : depuis etape_ballon.pkl (traj avant
    remplissage) si présent, sinon trajectoires.csv."""
    import pickle
    res = Path(job_dir) / "resultats"
    pk = res / "etape_ballon.pkl"
    if pk.exists():
        c = pickle.loads(pk.read_bytes())
        f0, st, fs = c["f_start"], c["stride"], c["fps_src"]
        by = {}
        for pid, p in c["players"].items():
            tr = p["traj"]
            ok = np.flatnonzero(np.isfinite(tr[:, 0]))
            by[str(pid)] = [{"frame": f0 + f * st, "t_s": (f0 + f * st) / fs, "x_m": tr[f, 0], "y_m": tr[f, 1],
                             "joueuse": p["label"], "equipe": p["team_name"], "gk": p.get("cls") == "GK"} for f in ok]
        return by
    by = {}
    with open(res / "trajectoires.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            by.setdefault(r["id"], []).append(r)
    return by


def player_crops(job_dir, video, cfg, rows, k=10, size=48, rng=None, track=None, k1=None):
    """k découpes du bonnet d'une joueuse, réparties dans le temps, en privilégiant les gros bonnets."""
    import copy
    from .ball_review import _read
    if track is None:
        track, k1, cfg = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    rng = rng or np.random.default_rng(0)
    if not rows:
        return []
    idx = np.linspace(0, len(rows) - 1, num=min(len(rows), 4 * k)).astype(int)
    cand = []
    for i in idx:
        r = rows[i]
        fr = int(r["frame"])
        t = float(r["t_s"])
        cam = track.camera_at(t)
        X = np.array([float(r["x_m"]), float(r["y_m"]), cfg.cap_height_m])
        uv = cam.project(X.reshape(1, 3)).reshape(-1)
        rad = float(cam.apparent_radius_px(X, cfg.cap_radius_m))
        if np.all(np.isfinite(uv)) and np.isfinite(rad):
            cand.append((rad, fr, float(uv[0]), float(uv[1])))
    if not cand:
        return []
    cand.sort(key=lambda c: -c[0])
    # les plus gros bonnets, mais étalés dans le temps
    keep, used = [], []
    for c in cand:
        if all(abs(c[1] - u) > 30 for u in used):
            keep.append(c)
            used.append(c[1])
        if len(keep) >= k:
            break
    out = []
    for rad, fr, u, v in sorted(keep, key=lambda c: c[1]):
        img, _, _ = _read(video, fr, k1)
        if img is None:
            continue
        half = int(max(8, 1.7 * rad))
        x0, y0 = int(u) - half, int(v) - half
        if x0 < 0 or y0 < 0 or x0 + 2 * half > img.shape[1] or y0 + 2 * half > img.shape[0]:
            continue
        crop = cv2.resize(img[y0:y0 + 2 * half, x0:x0 + 2 * half], (size, size), interpolation=cv2.INTER_CUBIC)
        out.append({"frame": fr, "u": u, "v": v, "r": rad, "img": crop})
    return out


GK_NUMBERS = (1, 13)     # règle du water-polo : la gardienne porte le 1 (titulaire) ou le 13 (remplaçante)


def _raw_labels(job_dir):
    f = Path(job_dir) / "numeros_joueuses.jsonl"
    out = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                a = json.loads(line)
                out[str(a["id"])] = a
    return out


def _stage(job_dir):
    import pickle
    pk = Path(job_dir) / "resultats" / "etape_ballon.pkl"
    if not pk.exists():
        return None, None
    return pickle.loads(pk.read_bytes()), str(int(pk.stat().st_mtime))


def freeze_labels(job_dir, n_anchor=30):
    """R45 : chaque numéro lu garde des points d'ancrage (image, position du bonnet à l'image) pris sur la piste
    de l'analyse courante. Après une nouvelle analyse, les pistes changent de numéro interne : les ancres
    permettent de retrouver la ou les nouvelles pistes de la même joueuse (labels())."""
    c, sig = _stage(job_dir)
    if c is None:
        return 0
    raw = _raw_labels(job_dir)
    n = 0
    for pid, a in raw.items():
        if a.get("ancres") or a.get("sig") not in (None, sig):
            continue
        p = c["players"].get(int(pid)) if pid.isdigit() else None
        if p is None or p.get("pix") is None:
            continue
        pix = np.asarray(p["pix"], float)
        ok = np.flatnonzero(np.isfinite(pix[:, 0]))
        if len(ok) == 0:
            continue
        pick = ok[np.linspace(0, len(ok) - 1, min(n_anchor, len(ok))).astype(int)]
        a["ancres"] = [[int(c["f_start"] + f * c["stride"]), float(pix[f, 0]), float(pix[f, 1]), float(pix[f, 2])] for f in pick]
        a["sig"] = sig
        n += 1
    f = Path(job_dir) / "numeros_joueuses.jsonl"
    with open(f, "w", encoding="utf-8") as fh:
        for a in raw.values():
            fh.write(json.dumps(a, ensure_ascii=False) + "\n")
    return n


def labels(job_dir):
    """Numéros lus, par piste de l'analyse COURANTE. Les lectures faites sur une analyse précédente sont
    reportées sur les nouvelles pistes grâce à leurs ancres (vote : toute nouvelle piste qui passe sur au moins
    20 % des ancres, à moins de 1,5 rayon)."""
    raw = _raw_labels(job_dir)
    c, sig = _stage(job_dir)
    out = {}
    stale = []
    for pid, a in raw.items():
        if a.get("sig") in (None, sig) and not (a.get("sig") is None and a.get("ancres")):
            out[pid] = a
        elif a.get("ancres"):
            stale.append(a)
    if c is None or not stale:
        return out
    f0, st = c["f_start"], c["stride"]
    pix = {pid: np.asarray(p["pix"], float) for pid, p in c["players"].items() if p.get("pix") is not None}
    for a in stale:
        votes = {}
        for fr, u, v, r in a["ancres"]:
            k = int(round((fr - f0) / st))
            for pid, P in pix.items():
                if 0 <= k < len(P) and np.isfinite(P[k, 0]) and np.hypot(P[k, 0] - u, P[k, 1] - v) < 1.5 * max(r, 8.0):
                    votes[pid] = votes.get(pid, 0) + 1
        for pid, nv in votes.items():
            if nv >= max(2, 0.2 * len(a["ancres"])) and str(pid) not in out:
                out[str(pid)] = dict(a, id=str(pid), reporte=True)
    return out


def record(job_dir, rows):
    with open(Path(job_dir) / "numeros_joueuses.jsonl", "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(dict(r, quand=time.strftime("%Y-%m-%d %H:%M:%S")), ensure_ascii=False) + "\n")
    return len(rows)


def _small(imgs):
    return np.array([cv2.resize(i, (ball_learn.PATCH, ball_learn.PATCH), interpolation=cv2.INTER_AREA) for i in imgs],
                    np.uint8).reshape(-1, ball_learn.PATCH, ball_learn.PATCH, 3)


class NumberReader:
    """Un modèle « un contre tous » par identité (équipe+numéro). predict_player moyenne les probabilités."""

    def __init__(self, models):
        self.models = models          # {"B3": BallClassifier, …}

    def proba(self, imgs):
        F = features(_small(imgs))
        keys = sorted(self.models)
        P = np.stack([self.models[k].proba(F) for k in keys], 1)
        return keys, P

    def predict_player(self, imgs, team=None, min_ratio=1.6):
        """Numéro de la joueuse : moyenne des log-probabilités sur ses passages ; attribué si le meilleur
        dépasse le second d'un facteur min_ratio (sinon None). Renvoie (identité, part du meilleur)."""
        if not imgs:
            return None, 0.0
        keys, P = self.proba(imgs)
        if team is not None:
            sel = [i for i, k in enumerate(keys) if k[0] == team]
            if not sel:
                return None, 0.0
            keys = [keys[i] for i in sel]
            P = P[:, sel]
        lg = np.log(np.clip(P, 1e-4, 1)).mean(0)
        m = np.exp(lg - lg.max())
        m = m / m.sum()
        o = np.argsort(-m)
        best, second = m[o[0]], (m[o[1]] if len(o) > 1 else 1e-6)
        if best / max(second, 1e-6) >= min_ratio:
            return keys[o[0]], float(best)
        return None, float(best)

    def save(self, path):
        d = {}
        for k, m in self.models.items():
            d.update({f"{k}__w": m.w, f"{k}__b": m.b, f"{k}__mu": m.mu, f"{k}__sd": m.sd})
        np.savez(path, **d)

    @classmethod
    def load(cls, path):
        z = np.load(path)
        keys = sorted({k.split("__")[0] for k in z.files})
        return cls({k: BallClassifier(z[f"{k}__w"], float(z[f"{k}__b"]), z[f"{k}__mu"], z[f"{k}__sd"]) for k in keys})


def train(samples):
    """samples : liste de (vignette, identité « B3 », groupe joueuse)."""
    X = _small([s[0] for s in samples])
    y = np.array([s[1] for s in samples])
    Xa = np.concatenate([X, X[:, :, ::-1]])           # retournement : le numéro se lit aussi en miroir de biais
    ya = np.concatenate([y, y])
    F = features(Xa)
    models = {k: BallClassifier().fit(F, (ya == k).astype(int)) for k in sorted(set(y))}
    return NumberReader(models)


def leave_player_out(samples):
    """Exactitude par joueuse : chaque joueuse retirée de l'apprentissage, puis reconnue sur ses vignettes."""
    groups = sorted({s[2] for s in samples})
    res = []
    for g in groups:
        tr = [s for s in samples if s[2] != g]
        te = [s for s in samples if s[2] == g]
        if len({s[1] for s in tr}) < 2 or te[0][1] not in {s[1] for s in tr}:
            res.append((g, te[0][1], None, 0.0))       # identité jamais vue ailleurs : pas mesurable
            continue
        rd = train(tr)
        pred, conf = rd.predict_player([s[0] for s in te], team=te[0][1][0])
        res.append((g, te[0][1], pred, conf))
    return res


def make_player_board(job_dir, video, cfg, n_players=6, k=10, offset=0, tile=96):
    """Planche « une ligne = une joueuse suivie » : k bonnets de la même piste à différents moments. Le relecteur
    lit le numéro là où il est visible (vaut pour toute la piste), « ? » si jamais lisible, « x » si la piste
    mélange plusieurs joueuses."""
    import copy
    track, k1, cfg2 = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    by = player_rows(job_dir)
    done = labels(job_dir)
    order = sorted((pid for pid in by if pid not in done), key=lambda p: -len(by[p]))
    order = order[offset:offset + n_players]
    rows, meta = [], []
    for pid in order:
        r0 = by[pid]
        crops = player_crops(job_dir, video, cfg2, r0, k=k, track=track, k1=k1)
        if not crops:
            continue
        tiles = [cv2.resize(c["img"], (tile, tile), interpolation=cv2.INTER_CUBIC) for c in crops]
        tiles += [np.zeros((tile, tile, 3), np.uint8)] * (k - len(tiles))
        lab = np.zeros((tile, 110, 3), np.uint8)
        name = (r0[0].get("joueuse") or "")[:8]
        team = (r0[0].get("equipe") or "")[:9]
        dur = len(r0)
        cv2.putText(lab, "ABCDEFGHIJ"[len(meta)], (4, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        cv2.putText(lab, name, (4, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
        cv2.putText(lab, team, (4, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
        cv2.putText(lab, f"{dur} pts", (4, 88), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)
        rows.append(np.hstack([lab] + tiles))
        meta.append({"id": pid, "joueuse": r0[0].get("joueuse"), "equipe": r0[0].get("equipe"),
                     "crops": [{k_: c[k_] for k_ in ("frame", "u", "v", "r")} for c in crops]})
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return (buf.tobytes() if ok else None), meta


# --- vues lisibles : pour les pistes dont le numéro est connu, quelles vues montrent vraiment le numéro --------
def make_views_board(job_dir, video, cfg, n_players=6, k=10, tile=112):
    import copy
    track, k1, cfg2 = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    by = player_rows(job_dir)
    labs = labels(job_dir)
    seen = {str(v["id"]) for v in views(job_dir)}
    todo = [pid for pid, a in labs.items() if isinstance(a.get("numero"), int) and pid in by and pid not in seen]
    rows, meta = [], []
    for pid in todo[:n_players]:
        crops = player_crops(job_dir, video, cfg2, by[pid], k=k, track=track, k1=k1, size=tile,
                             rng=np.random.default_rng(len(seen) + len(meta)))
        if not crops:
            continue
        tiles = []
        for j, c in enumerate(crops):
            t = c["img"].copy()
            cv2.rectangle(t, (0, 0), (18, 16), (0, 0, 0), -1)
            cv2.putText(t, str(j), (3, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            tiles.append(t)
        tiles += [np.zeros((tile, tile, 3), np.uint8)] * (k - len(tiles))
        lab = np.zeros((tile, 90, 3), np.uint8)
        a = labs[pid]
        cv2.putText(lab, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[len(meta) % 26], (4, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        cv2.putText(lab, f"n {a['numero']}", (4, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        cv2.putText(lab, str(a.get("equipe") or "")[:8], (4, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)
        rows.append(np.hstack([lab] + tiles))
        meta.append({"id": pid, "equipe": a.get("equipe"), "numero": a["numero"],
                     "crops": [{k_: c[k_] for k_ in ("frame", "u", "v", "r")} for c in crops]})
    if not rows:
        return None, []
    board = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 60, np.uint8)]) for r in rows])
    ok, buf = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return (buf.tobytes() if ok else None), meta


def views(job_dir):
    f = Path(job_dir) / "numeros_vues.jsonl"
    if not f.exists():
        return []
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def record_views(job_dir, meta, answers):
    """answers[i] : chaîne des indices des vues où le numéro se lit (« 0379 », « - » aucune, « x » piste fausse)."""
    out = []
    for m, ans in zip(meta, answers):
        ans = str(ans or "").strip()
        if ans == "x":
            out.append({"id": m["id"], "piste_fausse": True})
            continue
        ok = {int(ch) for ch in ans if ch.isdigit()}
        for j, c in enumerate(m["crops"]):
            out.append(dict(c, id=m["id"], equipe=m["equipe"], numero=m["numero"] if j in ok else None))
    with open(Path(job_dir) / "numeros_vues.jsonl", "a", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(out)


def export_views(job_dir, video, cfg, size=40, tight=1.2):
    """Découpes serrées (tight × rayon) des vues étiquetées : (X, numéro ou 0 = illisible, groupe piste)."""
    import copy
    from .ball_review import _read
    _, k1, _ = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    X, y, g = [], [], []
    for a in views(job_dir):
        if a.get("piste_fausse"):
            continue
        img, _, _ = _read(video, a["frame"], k1)
        if img is None:
            continue
        half = int(max(6, tight * a["r"]))
        x0, y0 = int(a["u"]) - half, int(a["v"]) - half
        if x0 < 0 or y0 < 0 or x0 + 2 * half > img.shape[1] or y0 + 2 * half > img.shape[0]:
            continue
        X.append(cv2.resize(img[y0:y0 + 2 * half, x0:x0 + 2 * half], (size, size), interpolation=cv2.INTER_AREA))
        y.append(int(a["numero"]) if a.get("numero") else 0)
        g.append(str(a["id"]))
    return np.array(X, np.uint8), np.array(y), np.array(g)
