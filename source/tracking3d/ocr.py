"""Lecture des numéros de bonnet (Tesseract) avec vote temporel par piste.

Réalité terrain : sur un plan large 720p, un bonnet fait ~8-14 px de rayon et le numéro
3-6 px de haut ; la lecture n'est fiable que sur les joueuses proches de la caméra ou
sur des plans plus serrés / en 1080p. Le vote sur toute la durée d'une piste compense :
il suffit de quelques lectures correctes pour identifier la joueuse. Une table de
correction manuelle (identities.csv) permet de compléter.
"""
from __future__ import annotations

import re

import cv2
import numpy as np

try:
    import pytesseract
    _HAS_TESS = True
except Exception:  # pragma: no cover
    _HAS_TESS = False

_CONF = "--psm 7 -c tessedit_char_whitelist=0123456789"


def preprocess(crop_bgr, r_px):
    """Isole le disque du bonnet, sépare chiffres / bonnet par Otsu sur les seuls pixels du
    disque, et produit des chiffres noirs sur fond blanc, agrandis (~70 px de haut)."""
    g = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = g.shape
    yy, xx = np.mgrid[:h, :w]
    disk = (xx - w / 2 + 0.5) ** 2 + (yy - h / 2 + 0.5) ** 2 <= (0.92 * r_px) ** 2
    vals = g[disk].astype(np.uint8)
    if vals.size < 10 or vals.std() < 6:
        return None
    thr, _ = cv2.threshold(vals.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    fg_dark = (vals < thr).mean() < 0.5          # les chiffres sont la classe minoritaire
    digits = (g < thr) if fg_dark else (g > thr)
    digits &= disk
    img = np.where(digits, 0, 255).astype(np.uint8)
    scale = 70.0 / max(h, 1)
    img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
    img = cv2.GaussianBlur(img, (5, 5), 0)
    _, img = cv2.threshold(img, 128, 255, cv2.THRESH_BINARY)
    return cv2.copyMakeBorder(img, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)


def read_number(frame, u, v, r_px, cls, roster=range(1, 15)):
    """Retourne (numéro, confiance 0-1) ou None."""
    if not _HAS_TESS or not np.isfinite(r_px):
        return None
    h, w = frame.shape[:2]
    rr = int(max(5, np.ceil(r_px)))
    x1, x2 = int(u - rr), int(u + rr)
    y1, y2 = int(v - rr), int(v + rr)
    if x1 < 0 or y1 < 0 or x2 >= w or y2 >= h:
        return None
    crop = frame[y1:y2, x1:x2]
    img = preprocess(crop, r_px)
    if img is None:
        return None
    best = None
    for psm in (8, 10):
        try:
            d = pytesseract.image_to_data(img, config=f"--psm {psm} -c tessedit_char_whitelist=0123456789",
                                          output_type=pytesseract.Output.DICT)
        except Exception:
            continue
        best = _best(d, roster, best)
        if best is not None and best[1] > 0.8:
            break
    return best


def _best(d, roster, best):
    for txt, conf in zip(d["text"], d["conf"]):
        txt = re.sub(r"\D", "", str(txt))
        try:
            conf = float(conf)
        except ValueError:
            continue
        if not txt or conf < 40:
            continue
        n = int(txt)
        if n in roster and (best is None or conf / 100.0 > best[1]):
            best = (n, conf / 100.0)
    return best
