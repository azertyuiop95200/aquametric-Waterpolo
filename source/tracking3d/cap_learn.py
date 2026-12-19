"""R41 : tri appris des bonnets (équipe A / équipe B / gardienne / rien), appris sur le match lui-même.

Les masques de couleur (blanc, foncé, rouge) proposent beaucoup de candidats faux : écume et reflets blancs,
lignes noires du fond du bassin, maillots foncés, lignes d'eau. Un relecteur (personne ou Claude) étiquette des
planches de candidats ; un classifieur (mêmes descripteurs que le ballon) décide ensuite pour chaque candidat.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np

from . import ball_learn
from .ball_learn import BallClassifier, _patch, features

CLASSES = ("A", "B", "GK")


def cap_patch(img, d):
    return _patch(img, d.u, d.v, max(4.0, float(d.r_px)) * 1.15)


class CapSorter:
    """Un modèle « un contre tous » par classe ; renvoie (classe, proba) ou (None, proba max)."""

    # seuils par classe (validation croisée, 581 étiquettes GWP–CNM) : bonnets blancs 0,85 -> précision ~0,85 pour
    # un rappel ~0,66 (l'écume ressemble au bonnet blanc) ; foncés et gardiennes 0,6
    THR = {"A": 0.85, "B": 0.6, "GK": 0.6}

    def __init__(self, models, thr=None, gen=1):
        self.models = models
        self.gen = gen          # 2 : appris sur les candidats du générateur R44 (tous les objets non-eau)
        self.thr = dict(self.THR) if thr is None or not isinstance(thr, dict) else thr

    def classify(self, img, dets):
        pts = [cap_patch(img, d) for d in dets]
        ok = [i for i, p in enumerate(pts) if p is not None]
        out = [(None, 0.0)] * len(dets)
        if not ok:
            return out
        F = features([pts[i] for i in ok])
        P = np.stack([self.models[c].proba(F) for c in CLASSES], 1)
        for i, row in zip(ok, P):
            j = int(np.argmax(row))
            out[i] = (CLASSES[j], float(row[j])) if row[j] >= self.thr[CLASSES[j]] else (None, float(row[j]))
        return out

    def save(self, path):
        d = {}
        for c in CLASSES:
            m = self.models[c]
            d.update({f"{c}_w": m.w, f"{c}_b": m.b, f"{c}_mu": m.mu, f"{c}_sd": m.sd})
        np.savez(path, thr=np.array([self.thr[c] for c in CLASSES]), gen=np.array(self.gen), **d)

    @classmethod
    def load(cls, path):
        z = np.load(path)
        models = {c: BallClassifier(z[f"{c}_w"], float(z[f"{c}_b"]), z[f"{c}_mu"], z[f"{c}_sd"]) for c in CLASSES}
        n_feat = features(np.zeros((1, ball_learn.PATCH, ball_learn.PATCH, 3), np.uint8)).shape[1]
        if models["A"].w.shape[0] != n_feat:
            return None
        t = np.atleast_1d(z["thr"])
        gen = int(z["gen"]) if "gen" in z.files else 1
        return cls(models, {c: float(t[i]) for i, c in enumerate(CLASSES)} if t.size == 3 else None, gen=gen)


_CACHE: dict = {}


V2_PATH = Path(__file__).resolve().parent / "data" / "bonnets_tri_v2.npz"
V3_PATH = Path(__file__).resolve().parent / "data" / "bonnets_tri_v3.npz"
CTX_SCALE = 2.6       # R46 : 2e vignette, 2,6 rayons : la tête dans son entourage (maillot, écume, ballon, bord)


class MLPSorter:
    """R46 — tri des bonnets de 3e génération : petit réseau de neurones (une couche cachée, ReLU) sur les
    caractéristiques de deux vignettes (la tête, puis la tête dans son entourage). Appris hors du PC
    (scikit-learn) sur 48 images entières de Q2 GWP–CNM (32 pointées ou relues par Claude, 16 par
    l'utilisatrice sur la page joueuses-verif, relues et corrigées par Claude) ; les vrais candidats proches d'un
    bonnet servent aussi d'exemples. Ici seulement l'inférence, en numpy.
    Image retirée de l'apprentissage, seuil 0,7, une tête = une détection (3 rayons), détection comptée juste à
    moins d'une taille de tête : 87 % des bonnets trouvés, 87 % des cercles justes, équipe juste 95 % (48 images)."""

    LABELS = ("-",) + tuple(CLASSES)

    def __init__(self, mu, sd, W1, b1, W2, b2, thr=0.6):
        self.mu, self.sd, self.W1, self.b1, self.W2, self.b2 = mu, sd, W1, b1, W2, b2
        self.thr = {c: float(thr) for c in CLASSES}
        self.gen = 3

    def proba(self, F):
        z = (F - self.mu) / self.sd
        h = np.maximum(z @ self.W1 + self.b1, 0)
        o = h @ self.W2 + self.b2
        o = np.exp(o - o.max(1, keepdims=True))
        return o / o.sum(1, keepdims=True)

    def classify(self, img, dets):
        out = [(None, 0.0)] * len(dets)
        pa, ok = [], []
        for i, d in enumerate(dets):
            a = _patch(img, d.u, d.v, max(4.0, float(d.r_px)) * 1.15)
            if a is not None:
                pa.append(a), ok.append(i)
        if not ok:
            return out
        # R50 : premier tri très rapide (statistiques de couleur/contraste) : écarte ~68 % des candidats (reflets,
        # lignes du fond) en gardant 99,4 % des vrais bonnets (validation par planche retirée, 48 planches) ;
        # le tri précis ne voit plus que le reste
        pre = load_prefilter()
        if pre is not None:
            keep = pre.keep(pa)
            pa = [a for a, k in zip(pa, keep) if k]
            ok = [i for i, k in zip(ok, keep) if k]
            if not ok:
                return out
        pb, ok2, pa2 = [], [], []
        for a, i in zip(pa, ok):
            d = dets[i]
            b = _patch(img, d.u, d.v, max(4.0, float(d.r_px)) * CTX_SCALE)
            if b is not None:
                pa2.append(a), pb.append(b), ok2.append(i)
        pa, ok = pa2, ok2
        if not ok:
            return out
        P = self.proba(np.hstack([features(pa), features(pb)]))
        for i, row in zip(ok, P):
            j = 1 + int(np.argmax(row[1:]))
            c = self.LABELS[j]
            out[i] = (c, float(row[j])) if row[j] >= self.thr[c] else (None, float(row[j]))
        return out

    def save(self, path):
        np.savez(path, kind=np.array("mlp"), mu=self.mu, sd=self.sd, W1=self.W1, b1=self.b1, W2=self.W2,
                 b2=self.b2, thr=np.array(self.thr["A"]))

    @classmethod
    def load(cls, path):
        z = np.load(path)
        return cls(z["mu"], z["sd"], z["W1"], z["b1"], z["W2"], z["b2"], float(z["thr"]))


def _load_cached(p):
    key = (str(p), p.stat().st_mtime)
    if key not in _CACHE:
        try:
            z = np.load(p)
            _CACHE[key] = MLPSorter.load(p) if "kind" in z.files else CapSorter.load(p)
        except Exception:  # noqa: BLE001
            _CACHE[key] = None
    return _CACHE[key]


def load_sorter(job_dir):
    """Tri des bonnets d'un match étiqueté : le sien s'il est de 2e génération (R44), sinon le modèle R44 livré,
    sinon son ancien tri. R44 : appris sur 9 images entières de GWP–CNM étiquetées par Claude + 581 vignettes."""
    p = Path(job_dir) / "bonnets_tri.npz"
    own = _load_cached(p) if p.exists() else None
    if own is not None and getattr(own, "gen", 1) >= 2:
        return own
    if own is None:
        return None                 # match jamais étiqueté : détection couleur seule (le modèle R44 est appris
                                    # sur GWP–CNM, bonnets blancs / foncés)
    for path in (V3_PATH, V2_PATH):
        if path.exists():
            m = _load_cached(path)
            if m is not None:
                return m
    return own


def avis(job_dir):
    f = Path(job_dir) / "bonnets_avis.jsonl"
    if not f.exists():
        return []
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def record(job_dir, rows):
    with open(Path(job_dir) / "bonnets_avis.jsonl", "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(dict(r, quand=time.strftime("%Y-%m-%d %H:%M:%S")), ensure_ascii=False) + "\n")
    return len(rows)


def labelled_set(job_dir, video, cfg, with_groups=False):
    """Vignettes étiquetées depuis bonnets_avis.jsonl : (X, y) avec y dans {"A","B","GK","-"}."""
    import copy
    from .ball_review import _read
    _, k1, _ = ball_learn.job_context(job_dir, copy.deepcopy(cfg))
    X, y, g = [], [], []
    by_frame = {}
    for a in avis(job_dir):
        by_frame.setdefault(a["frame"], []).append(a)
    for fr, rows in by_frame.items():
        img, _, _ = _read(video, fr, k1)
        if img is None:
            continue
        for a in rows:
            if a["label"] not in ("A", "B", "GK", "-"):
                continue
            p = _patch(img, a["u"], a["v"], max(4.0, float(a["r"])) * 1.15)
            if p is not None:
                X.append(p); y.append(a["label"]); g.append(fr)
    X = np.array(X, np.uint8).reshape(-1, ball_learn.PATCH, ball_learn.PATCH, 3)
    return (X, np.array(y), np.array(g)) if with_groups else (X, np.array(y))


def _augment(X, y):
    rot = [np.ascontiguousarray(np.flip(X, 2))]           # retournement gauche-droite seulement (numéros)
    return np.concatenate([X] + rot), np.concatenate([y, y])


def train(X, y, thr=None):
    X, y = _augment(X, y)
    F = features(X)
    models = {c: BallClassifier().fit(F, (y == c).astype(int)) for c in CLASSES}
    return CapSorter(models, thr)


def cross_validate(X, y, groups, k=5, thr=None):
    """Exactitude par vignette en validation croisée par image (groups = numéro d'image)."""
    ug = np.unique(groups)
    fold = {g: i % k for i, g in enumerate(ug)}
    fid = np.array([fold[g] for g in groups])
    pred = np.empty(len(y), object)
    for i in range(k):
        tr, te = fid != i, fid == i
        if not te.any():
            continue
        s = train(X[tr], y[tr], thr)
        F = features(X[te])
        P = np.stack([s.models[c].proba(F) for c in CLASSES], 1)
        pred[te] = [CLASSES[int(np.argmax(r))] if r.max() >= s.thr[CLASSES[int(np.argmax(r))]] else "-" for r in P]
    return pred



PREFILTER_PATH = Path(__file__).resolve().parent / "data" / "bonnets_prefiltre.npz"
_PRE = {}


def cheap_features(patches):
    """R50 : 25 statistiques très rapides d'une vignette 32×32 (centre / anneau : saturation, luminosité, teinte,
    contrastes, proportions de couleurs franches)."""
    import cv2
    from .ball_learn import _geom
    P = np.asarray(patches, np.uint8).reshape(-1, 32, 32, 3)
    n = len(P)
    c, r = _geom()
    hsv = cv2.cvtColor(P.reshape(n * 32, 32, 3), cv2.COLOR_BGR2HSV).reshape(n, 32, 32, 3).astype(np.float32)
    g = P.astype(np.float32).mean(3)
    out = []
    for m in (c, r):
        h = hsv[:, m]
        out += [h[..., 1].mean(1) / 255, h[..., 2].mean(1) / 255, h[..., 1].std(1) / 255, h[..., 2].std(1) / 255,
                np.cos(h[..., 0] / 90 * np.pi).mean(1), np.sin(h[..., 0] / 90 * np.pi).mean(1)]
    gx = np.abs(np.diff(g, axis=2)).mean((1, 2)) / 255
    gy = np.abs(np.diff(g, axis=1)).mean((1, 2)) / 255
    out += [gx, gy, (g[:, c].mean(1) - g[:, r].mean(1)) / 255]
    H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    cols = [((H >= 155) | (H <= 6)) & (S >= 60) & (V >= 70), (S < 45) & (V >= 150), (V < 90),
            (H >= 65) & (H <= 99) & (S >= 50), (H >= 5) & (H <= 20) & (S >= 40) & (V >= 90)]
    for m in (c, r):
        out += [cc[:, m].mean(1) for cc in cols]
    return np.stack(out, 1).astype(np.float32)


class Prefilter:
    def __init__(self, z):
        self.mu, self.sd = z["mu"], z["sd"]
        self.W1, self.b1, self.W2, self.b2 = z["W1"], z["b1"], z["W2"], z["b2"]
        self.thr = float(z["thr_logit"])

    def keep(self, patches):
        X = (cheap_features(patches) - self.mu) / self.sd
        h = np.maximum(X @ self.W1 + self.b1, 0)
        return (h @ self.W2 + self.b2).ravel() >= self.thr


def load_prefilter():
    if os.getenv("AQUAMETRIC_PREFILTRE", "1") == "0" or not PREFILTER_PATH.exists():
        return None
    key = PREFILTER_PATH.stat().st_mtime
    if key not in _PRE:
        _PRE.clear()
        _PRE[key] = Prefilter(dict(np.load(PREFILTER_PATH)))
    return _PRE[key]
