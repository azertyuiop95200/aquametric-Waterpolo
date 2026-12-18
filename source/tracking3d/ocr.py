"""Lecture des numéros de bonnet (Tesseract, sinon RapidOCR) avec vote temporel par piste.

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
_STATUS = None


def ocr_status():
    """État du lecteur de numéros : (disponible, message). Sous Windows, Tesseract installé hors du PATH
    (emplacements habituels, ou variable AQUAMETRIC_TESSERACT) est trouvé et utilisé."""
    global _STATUS, _HAS_TESS
    if _STATUS is not None:
        return _STATUS
    if not _HAS_TESS:
        _STATUS = _rapid_status() or (False, "module pytesseract absent")
        return _STATUS
    import os
    import shutil
    cands = [os.getenv("AQUAMETRIC_TESSERACT") or "", shutil.which("tesseract") or "",
             r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
             os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
             os.path.expandvars(r"%LOCALAPPDATA%\AquaMetric\Tesseract-OCR\tesseract.exe")]
    for c in cands:
        if c and os.path.isfile(c):
            pytesseract.pytesseract.tesseract_cmd = c
            break
    try:
        v = pytesseract.get_tesseract_version()
        _STATUS = (True, f"Tesseract {v}")
    except Exception:  # noqa: BLE001
        _HAS_TESS = False
        _STATUS = _rapid_status() or (False, "programme Tesseract introuvable")
    return _STATUS


_RAPID = None


def _rapid_engine():
    """Lecteur de secours RapidOCR (module Python, modèles inclus, installé avec AquaMetric) : utilisé quand
    le programme Tesseract n'est pas installé. Reconnaissance seule, sur l'image du bonnet déjà isolée."""
    global _RAPID
    if _RAPID is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _RAPID = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        except Exception:  # noqa: BLE001
            _RAPID = False
    return _RAPID or None


def _rapid_status():
    return (True, "RapidOCR (Tesseract absent)") if _rapid_engine() is not None else None


def _rapid_read(img, roster):
    eng = _rapid_engine()
    if eng is None:
        return None
    try:
        rgb = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img
        res, _ = eng(rgb, use_det=False, use_cls=False, use_rec=True)
    except Exception:  # noqa: BLE001
        return None
    best = None
    for row in res or []:
        txt, conf = (row[0], row[1]) if len(row) == 2 else (row[1], row[2])
        txt = re.sub(r"\D", "", str(txt))
        try:
            conf = float(conf)
        except (TypeError, ValueError):
            continue
        if txt and 0 < len(txt) <= 2 and int(txt) in roster and conf >= 0.5 and (best is None or conf > best[1]):
            best = (int(txt), conf)
    return best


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
    if not ocr_status()[0] or not np.isfinite(r_px):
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
    if not _HAS_TESS:
        return _rapid_read(img, roster)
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


def _crop(frame, u, v, half):
    h, w = frame.shape[:2]
    half = int(max(6, half))
    x1, y1, x2, y2 = int(u) - half, int(v) - half, int(u) + half, int(v) + half
    if x1 < 0 or y1 < 0 or x2 > w or y2 > h:
        return None
    return frame[y1:y2, x1:x2]


def read_number_variants(frame, u, v, r_px, roster=range(1, 31)):
    """R42 : essais de lecture du numéro (pour réglage sur les numéros lus à la main) : la méthode actuelle et des
    variantes (cadre plus large, image grise agrandie sans seuillage, inversée, petites rotations). Renvoie
    {variante: (numéro, confiance) ou None}."""
    out = {"actuel": read_number(frame, u, v, r_px, "?", roster)}
    eng = _rapid_engine()
    for k in (1.0, 1.4, 1.8):
        c = _crop(frame, u, v, k * r_px)
        if c is None:
            continue
        g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
        g = cv2.resize(g, None, fx=96.0 / g.shape[0], fy=96.0 / g.shape[0], interpolation=cv2.INTER_CUBIC)
        g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(g)
        for inv in (False, True):
            gi = 255 - g if inv else g
            best = None
            for ang in (0, -20, 20, -40, 40):
                if ang:
                    M = cv2.getRotationMatrix2D((gi.shape[1] / 2, gi.shape[0] / 2), ang, 1.0)
                    im = cv2.warpAffine(gi, M, (gi.shape[1], gi.shape[0]), borderMode=cv2.BORDER_REPLICATE)
                else:
                    im = gi
                im = cv2.copyMakeBorder(im, 12, 12, 12, 12, cv2.BORDER_REPLICATE)
                r = _rapid_read(im, roster) if eng is not None else None
                if r is not None and (best is None or r[1] > best[1]):
                    best = r
            out[f"gris_{k}_{'inv' if inv else 'dir'}"] = best
    return out
