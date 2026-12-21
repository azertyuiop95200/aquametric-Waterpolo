"""R51 : lecture des numéros de bonnet par un petit réseau de neurones (numpy pur, aucun module d'apprentissage
profond sur le PC) et vote sur les MEILLEURS MOMENTS de chaque joueuse.

Pourquoi : l'OCR générique lisait 0 numéro sur 14. On analyse une vidéo : on a tout le quart-temps pour attendre
qu'une joueuse passe près de la caméra, bonnet net et numéro face à l'objectif. Pour chaque piste on garde ses
meilleurs moments (gros bonnet, image nette), découpés dans l'image en PLEINE résolution (zoom), puis :

1. le lecteur donne pour chaque vignette un numéro (1 à 14) ou « illisible » ;
2. le vote par vraisemblance compare chaque hypothèse « cette joueuse porte le n » en tenant compte des
   confusions mesurées du lecteur (matrice C : ce qu'il répond pour un vrai n, et pour une vignette illisible).
   Un numéro fréquemment donné à tort (3, 10…) ne gagne pas par simple répétition.
3. le numéro n'est attribué que si la meilleure hypothèse dépasse nettement la suivante ; sinon « incertain »
   (aucun numéro plutôt qu'un faux).

Mesures (Q2 GWP–CNM, 2 340 vignettes lues par Claude, moments du match non vus à l'apprentissage) : voir
tracking3d/data/lecteur_numeros.json (champ « mesures »).
"""
from __future__ import annotations

import heapq
import json
from pathlib import Path

import cv2
import numpy as np

DATA = Path(__file__).resolve().parent / "data"
MODEL = DATA / "lecteur_numeros.npz"
SIZE = 64            # vignette : 2,2 rayons de demi-côté autour du bonnet, mise à 64×64
INPUT = 32


def crop(frame, u, v, r, size=SIZE):
    """Vignette du bonnet en pleine résolution (2,2 rayons de demi-côté)."""
    H, W = frame.shape[:2]
    half = int(max(6, 2.2 * r))
    x0, y0 = int(u) - half, int(v) - half
    if x0 < 0 or y0 < 0 or x0 + 2 * half > W or y0 + 2 * half > H:
        return None
    c = frame[y0:y0 + 2 * half, x0:x0 + 2 * half]
    return cv2.resize(c, (size, size), interpolation=cv2.INTER_AREA if 2 * half > size else cv2.INTER_CUBIC)


def prep(img, size=INPUT, keep=0.7):
    """Centre de la vignette en gris, polarité ramenée à « chiffre clair sur bonnet sombre », normalisé."""
    h = img.shape[0]
    c = int(h * (1 - keep) / 2)
    g = cv2.cvtColor(img[c:h - c, c:h - c], cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, (size, size), interpolation=cv2.INTER_AREA).astype(np.float32)
    if np.median(g[size // 4:3 * size // 4, size // 4:3 * size // 4]) > 130:
        g = 255 - g
    return (g - g.mean()) / (g.std() + 1e-3)


def sharpness(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_32F).var())


def _im2col(x, k=3):
    N, C, H, W = x.shape
    p = k // 2
    xp = np.pad(x, ((0, 0), (0, 0), (p, p), (p, p)))
    cols = np.empty((N, C, k, k, H, W), x.dtype)
    for i in range(k):
        for j in range(k):
            cols[:, :, i, j] = xp[:, :, i:i + H, j:j + W]
    return cols.transpose(0, 4, 5, 1, 2, 3).reshape(N * H * W, C * k * k)


class Reader:
    """conv3×3(16)-ReLU-max2-conv3×3(32)-ReLU-max2-fc128-ReLU-fc(K), poids appris hors ligne."""

    def __init__(self, p, classes, conf, lam=0.25, thr=0.7, margin=2.0, tta=None):
        self.tta = [float(a) for a in (tta or [])]     # R112 : lecture moyennée sur plusieurs angles (ex. 0, -12, 12°)
        self.p = {k: np.asarray(v, np.float32) for k, v in p.items()}
        self.classes = list(classes)
        self.C = np.asarray(conf, float)          # C[vrai, réponse], lignes normalisées
        self.lam, self.thr, self.margin = float(lam), float(thr), float(margin)
        self.x = self.classes.index("x")

    @classmethod
    def load(cls, path=MODEL):
        z = np.load(path, allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        p = {k: z[k] for k in ("W1", "b1", "W2", "b2", "W3", "b3", "W4", "b4")}
        return cls(p, meta["classes"], z["C"], meta.get("lam", 0.25), meta.get("seuil", 0.7), meta.get("marge", 2.0),
                   meta.get("tta"))

    def proba(self, crops):
        if not len(crops):
            return np.zeros((0, len(self.classes)))
        if self.tta:
            def rot(im, a):
                S = im.shape[0]
                A = cv2.getRotationMatrix2D((S / 2, S / 2), a, 1.0)
                return cv2.warpAffine(im, A, (S, S), borderMode=cv2.BORDER_REFLECT)
            return np.mean([self._proba([c if a == 0 else rot(c, a) for c in crops]) for a in self.tta], axis=0)
        return self._proba(crops)

    def _proba(self, crops):
        x = np.array([prep(c) for c in crops], np.float32)[:, None]
        p, N, S = self.p, x.shape[0], INPUT
        a1 = np.maximum(_im2col(x) @ p["W1"] + p["b1"], 0).reshape(N, S, S, -1).transpose(0, 3, 1, 2)
        m1 = a1.reshape(N, a1.shape[1], S // 2, 2, S // 2, 2).max((3, 5))
        a2 = np.maximum(_im2col(m1) @ p["W2"] + p["b2"], 0).reshape(N, S // 2, S // 2, -1).transpose(0, 3, 1, 2)
        m2 = a2.reshape(N, a2.shape[1], S // 4, 2, S // 4, 2).max((3, 5))
        h = np.maximum(m2.reshape(N, -1) @ p["W3"] + p["b3"], 0)
        o = h @ p["W4"] + p["b4"]
        o = o - o.max(1, keepdims=True)
        e = np.exp(o)
        return e / e.sum(1, keepdims=True)

    def answers(self, crops):
        """Réponse « dure » par vignette (indice de classe ; « x » sous le seuil de confiance)."""
        P = self.proba(crops)
        a = P.argmax(1)
        return np.where(P.max(1) >= self.thr, a, self.x), P

    def vote(self, crops, allowed=None):
        """Numéro de la joueuse d'après toutes ses vignettes : (numéro ou None, marge de vraisemblance, détail)."""
        if not len(crops):
            return None, 0.0, {}
        obs, _ = self.answers(crops)
        hyps = [i for i, c in enumerate(self.classes) if c != "x" and (allowed is None or int(c) in allowed)]
        if not hyps:
            return None, 0.0, {}
        ll = np.array([np.log(self.lam * self.C[h, obs] + (1 - self.lam) * self.C[self.x, obs]).sum() for h in hyps])
        order = np.argsort(-ll)
        best = hyps[order[0]]
        marg = float(ll[order[0]] - (ll[order[1]] if len(order) > 1 else -1e9))
        lus = {self.classes[k]: int(v) for k, v in zip(*np.unique(obs[obs != self.x], return_counts=True))}
        self.last_ranking = [(int(self.classes[hyps[i]]), float(ll[i])) for i in order]
        if marg < self.margin:
            return None, marg, lus
        return int(self.classes[best]), marg, lus


def resolve_conflicts(decisions, margin=2.0):
    """R51 (règle logique) : deux joueuses de la MÊME équipe présentes en même temps ne portent pas le même
    numéro. decisions : {piste: dict(cls, frames=set, ranking=[(n, ll)…], num, marg)}. En cas de conflit, la
    piste la plus sûre garde le numéro ; l'autre prend sa meilleure hypothèse suivante libre si elle reste nette
    (marge >= margin), sinon aucun numéro. Renvoie {piste: numéro ou None}."""
    out = {t: d["num"] for t, d in decisions.items()}
    order = sorted(decisions, key=lambda t: -decisions[t]["marg"])
    taken = []                                            # (cls, num, frames)
    for t in order:
        d = decisions[t]
        if out[t] is None:
            continue
        rank = d.get("ranking") or [(out[t], 0.0)]
        chosen = None
        for i, (n, ll) in enumerate(rank):
            nxt = rank[i + 1][1] if i + 1 < len(rank) else -1e9
            if i > 0 and ll - nxt < margin:
                break
            if all(not (c == d["cls"] and m == n and len(f & d["frames"]) > 0) for c, m, f in taken):
                chosen = n
                break
        out[t] = chosen
        if chosen is not None:
            taken.append((d["cls"], chosen, d["frames"]))
    return out


class BestShots:
    """Les K meilleurs moments de chaque piste (gros bonnet × netteté), vignettes pleine résolution."""

    def __init__(self, k=40, rmin=10.0, gap=6):
        self.k, self.rmin, self.gap = int(k), float(rmin), int(gap)
        self.heaps = {}
        self.last = {}

    def offer(self, tid, k, frame, u, v, r):
        if r < self.rmin or k - self.last.get(tid, -10 ** 9) < self.gap:
            return
        c = crop(frame, u, v, r)
        if c is None:
            return
        self.last[tid] = k
        q = float(r) * (1.0 + min(sharpness(c), 400.0) / 200.0)
        h = self.heaps.setdefault(tid, [])
        item = (q, k, c)
        if len(h) < self.k:
            heapq.heappush(h, item)
        elif q > h[0][0]:
            heapq.heapreplace(h, item)

    def crops(self, tid):
        return [c for _, _, c in sorted(self.heaps.get(tid, []), key=lambda t: -t[0])]

    def pooled(self, tids, k=24, gap=3):
        """Meilleurs moments d'une JOUEUSE (plusieurs morceaux de piste recollés) : les k meilleurs, espacés."""
        items = sorted((it for t in tids for it in self.heaps.get(t, [])), key=lambda it: -it[0])
        out, used = [], []
        for q, kk, c in items:
            if all(abs(kk - u) >= gap for u in used):
                out.append((kk, c))
                used.append(kk)
            if len(out) >= k:
                break
        return out

    def frames(self, tid):
        return sorted(k for _, k, _ in self.heaps.get(tid, []))


def available():
    return MODEL.exists()
