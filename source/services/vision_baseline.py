"""Evidence-first baseline computer-vision scan for owned local match video.

This module deliberately does NOT claim to recognize players, ball, passes, shots,
whistles or tactical systems. It performs inexpensive visual pre-analysis that is
useful before trained water-polo models are connected:
- video probe / duration / fps / resolution;
- sampled frame quality and pool-colour coverage;
- coarse visual motion and scene-cut signals;
- probable active-play windows (heuristic, not official periods);
- probable fixed scoreboard overlay regions (ROI candidates, not OCR);
- high-information review moments;
- contact sheet for human review.

Every output is labelled as heuristic so downstream product code cannot mistake it
for verified match truth.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any
import json
import math
import uuid

import cv2
import numpy as np

from services.browser_capture_media import ffprobe_video, normalize_browser_capture, read_frame_at


class VisionBaselineError(RuntimeError):
    pass


@dataclass
class FrameSignal:
    second: float
    pool_ratio: float
    motion_score: float
    scene_change: float
    active_score: float
    action_score: float


@dataclass
class ScoreboardCandidate:
    name: str
    x: float
    y: float
    w: float
    h: float
    score: float


@dataclass
class VideoScanResult:
    duration_seconds: float
    fps: float
    width: int
    height: int
    frame_count: int
    sample_interval_seconds: float
    samples: list[FrameSignal]
    video_type: str
    video_type_confidence: str
    active_windows: list[dict[str, float]]
    interesting_moments: list[dict[str, Any]]
    scoreboard_candidates: list[ScoreboardCandidate]
    avg_pool_ratio: float
    avg_motion_score: float
    scene_cut_rate: float
    active_seconds_estimate: float
    contact_sheet_file: str
    limitations: list[str]

    def summary_json(self) -> str:
        payload = asdict(self)
        payload["samples"] = [asdict(s) for s in self.samples]
        payload["scoreboard_candidates"] = [asdict(s) for s in self.scoreboard_candidates]
        return json.dumps(payload, ensure_ascii=False)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _pool_ratio(frame: np.ndarray) -> float:
    """Broad cyan/blue water coverage heuristic."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    lower = np.array([70, 35, 55], dtype=np.uint8)
    upper = np.array([120, 255, 255], dtype=np.uint8)
    mask = cv2.inRange(hsv, lower, upper)
    return float(np.count_nonzero(mask) / mask.size)


def _histogram(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _motion(prev_gray: np.ndarray | None, gray: np.ndarray) -> float:
    if prev_gray is None:
        return 0.0
    if prev_gray.shape != gray.shape:
        prev_gray = cv2.resize(prev_gray, (gray.shape[1], gray.shape[0]))
    diff = cv2.absdiff(prev_gray, gray)
    return _clamp(float(diff.mean()) / 55.0)


def _scene_change(prev_hist: np.ndarray | None, hist: np.ndarray) -> float:
    if prev_hist is None:
        return 0.0
    corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
    if math.isnan(corr):
        return 0.0
    return _clamp(1.0 - ((corr + 1.0) / 2.0))


def _region_score(frame: np.ndarray, rect: tuple[float, float, float, float]) -> float:
    h, w = frame.shape[:2]
    x, y, rw, rh = rect
    x1, y1 = int(x * w), int(y * h)
    x2, y2 = max(x1 + 1, int((x + rw) * w)), max(y1 + 1, int((y + rh) * h))
    roi = frame[y1:y2, x1:x2]
    if roi.size == 0:
        return 0.0
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 80, 180)
    edge_density = float(np.count_nonzero(edges) / edges.size)
    contrast = _clamp(float(gray.std()) / 80.0)
    return _clamp(edge_density * 2.4 + contrast * 0.35)


_SCOREBOARD_REGIONS: dict[str, tuple[float, float, float, float]] = {
    "top_wide": (0.00, 0.00, 0.72, 0.20),
    "bottom_wide": (0.00, 0.80, 0.72, 0.20),
    "top_left": (0.00, 0.00, 0.42, 0.20),
    "top_center": (0.24, 0.00, 0.52, 0.20),
    "top_right": (0.58, 0.00, 0.42, 0.20),
    "bottom_left": (0.00, 0.80, 0.42, 0.20),
    "bottom_center": (0.24, 0.80, 0.52, 0.20),
    "bottom_right": (0.58, 0.80, 0.42, 0.20),
}


# P1-546 : part minimale des images où un contour doit être présent pour compter comme « incrustation fixe ».
_PERSISTENT_EDGE_SHARE = 0.5


def _persistent_region_score(frames: list[np.ndarray], rect: tuple[float, float, float, float]) -> float:
    """P1-546 : même mesure que ``_region_score`` mais sur les seuls contours PRÉSENTS sur au moins la moitié des
    images. Un bandeau incrusté reste au même endroit ; tribune, public, reflets et vagues changent d'une image à
    l'autre (caméra qui panoramique, mouvement). Avant, une tribune très texturée en haut de l'image saturait le
    score des trois zones du haut et le bandeau du bas n'était jamais lu (0 lecture du score). Caméra fixe et décor
    immobile : contours identiques sur toutes les images → même score qu'avant."""
    h, w = frames[0].shape[:2]
    x, y, rw, rh = rect
    x1, y1 = int(x * w), int(y * h)
    x2, y2 = max(x1 + 1, int((x + rw) * w)), max(y1 + 1, int((y + rh) * h))
    counts = None
    grays = []
    used = 0
    for frame in frames:
        if frame.shape[:2] != (h, w):
            continue
        roi = frame[y1:y2, x1:x2]
        if roi.size == 0:
            return 0.0
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 80, 180) > 0
        counts = edges.astype(np.uint16) if counts is None else counts + edges
        grays.append(gray)
        used += 1
    if counts is None or used == 0:
        return 0.0
    persistent = counts >= max(2, int(math.ceil(used * _PERSISTENT_EDGE_SHARE)))
    edge_density = float(np.count_nonzero(persistent) / persistent.size)
    # Contraste de l'image MÉDIANE : une texture qui bouge s'y efface, une incrustation fixe y reste.
    contrast = _clamp(float(np.median(np.stack(grays), axis=0).std()) / 80.0)
    return _clamp(edge_density * 2.4 + contrast * 0.35)


# P2-548 : recadrage d'une zone candidate sur l'incrustation fixe qu'elle contient.
_REFINE_MAX_AREA_SHARE = 0.7      # au-delà, la zone est déjà « pleine » : inchangée
_REFINE_MIN_COMPONENT_SHARE = 0.15  # composantes gardées : ≥ 15 % de la plus grande
_REFINE_EDGE_SHARE = 0.8          # contour « fixe » pour le recadrage : présent sur ≥ 80 % des images
_REFINE_MOVING_STD = 25.0        # marge « qui bouge » : écart-type temporel médian (niveaux de gris)
_REFINE_MIN_SPECK_PX = 8          # points fixes isolés (hasard d'une texture qui défile) ignorés


def _refine_overlay_rect(frames: list[np.ndarray], rect: tuple[float, float, float, float]
                         ) -> tuple[float, float, float, float]:
    """P2-548 : un bandeau en haut à gauche entouré d'un public texturé qui défile faisait lire le public à Tesseract
    (texte poubelle, faux scores « 7–2 », « 7–4 »). On recadre la zone sur le rectangle englobant des contours FIXES
    (présents sur ≥ 80 % des images ; points isolés ignorés), élargi d'une marge (chrono dont les secondes changent).
    Zone inchangée si moins de 3 images, aucun contour fixe, ou si le cadre recadré couvre déjà ≥ 70 % de la zone
    (caméra fixe, décor immobile : rien à gagner, rien deviné)."""
    return _refine_overlay_rect_info(frames, rect)[0]


# P1-551 : largeur (part de la largeur de l'image) de la bande examinée au-delà d'un bord INTÉRIEUR de la zone.
_CUT_MARGIN_SHARE = 0.05
_CUT_MIN_PX = 6
_TOL_KERNEL = np.ones((3, 3), np.uint8)
_FRAME_LINE_SHARE = 0.6  # bord d'incrustation encadrée : contour fixe sur ≥ 60 % de la largeur / hauteur  # pixels de contour fixe dans la bande pour dire « l'incrustation continue »


def _overlay_continues_outside(frames: list[np.ndarray], zone_px: tuple[int, int, int, int],
                               box_px: tuple[int, int, int, int], size: tuple[int, int], used: int) -> bool:
    """P1-551 : l'incrustation fixe trouvée dans la zone continue-t-elle au-delà d'un bord intérieur de la zone (bord
    qui n'est pas celui de l'image) ? On cherche des contours FIXES (même règle : ≥ 80 % des images) dans une bande
    juste au-delà de ce bord, sur les lignes (ou colonnes) de l'incrustation. Le bord peut tomber entre deux
    caractères (« CNM 1 | 0 GWP ») : on ne demande pas que le contour touche le bord."""
    x1, y1, x2, y2 = zone_px
    bx1, by1, bx2, by2 = box_px
    w, h = size
    m = max(8, int(round(w * _CUT_MARGIN_SHARE)))
    strips = []
    if x2 < w and bx2 >= (x2 - x1) - m:
        strips.append((x2, y1 + by1, min(w, x2 + m), y1 + by2))
    if x1 > 0 and bx1 <= m:
        strips.append((max(0, x1 - m), y1 + by1, x1, y1 + by2))
    if y2 < h and by2 >= (y2 - y1) - m:
        strips.append((x1 + bx1, y2, x1 + bx2, min(h, y2 + m)))
    if y1 > 0 and by1 <= m:
        strips.append((x1 + bx1, max(0, y1 - m), x1 + bx2, y1))
    need = max(3, int(math.ceil(used * _REFINE_EDGE_SHARE)))
    for sx1, sy1, sx2, sy2 in strips:
        if sx2 - sx1 < 2 or sy2 - sy1 < 2:
            continue
        # Canny sur la bande élargie d'un pixel de chaque côté (le gradient du bord lui-même n'est pas un contour).
        ex1, ey1, ex2, ey2 = max(0, sx1 - 1), max(0, sy1 - 1), min(w, sx2 + 1), min(h, sy2 + 1)
        counts = None
        for frame in frames:
            if frame.shape[:2] != (h, w):
                continue
            edges = cv2.Canny(cv2.cvtColor(frame[ey1:ey2, ex1:ex2], cv2.COLOR_BGR2GRAY), 80, 180) > 0
            counts = edges.astype(np.uint16) if counts is None else counts + edges
        if counts is None:
            continue
        inner = counts[sy1 - ey1:sy2 - ey1, sx1 - ex1:sx2 - ex1]
        if int(np.count_nonzero(inner >= need)) >= _CUT_MIN_PX:
            return True
    return False


# P1-810 : texte de l'incrustation qui CHANGE (chrono, période) à côté du texte fixe (noms, tirets).
_CHANGING_TEXT_SHARE = 0.8        # colonne de texte : contours présents sur ≥ 80 % des images, où qu'ils soient
_CHANGING_TEXT_MAX_SHARE = 0.22   # prolongement maximal de chaque côté (part de la largeur de l'image)
_SMALL_TEXT_H = 20
_CHANGING_TEXT_MAX_NOISE = 0.02   # au-dessus / au-dessous du texte : fond calme (un public texturé ne l'est pas)


def _extend_to_changing_text(edge_maps: list[np.ndarray], fixed: np.ndarray, box: tuple[int, int, int, int],
                             frame_width: int) -> tuple[int, int]:
    """P1-810 : (gauche, droite) du cadre, prolongé jusqu'au texte voisin qui CHANGE d'une image à l'autre.

    Le recadrage P2-548 ne garde que les contours FIXES : sur « ROUEN 1 - 0 NICE  Q2 7:50 », le chrono (chiffres
    différents à chaque image) dépassait la marge et tombait hors du cadre : chrono jamais lu et période devinée sur un
    bout de texte coupé (« Q2 7 » lu « Q3% »). Une colonne de texte qui change a des contours sur presque toutes les
    images, mais jamais aux mêmes endroits, et rien au-dessus ni au-dessous ; un public ou une tribune en a partout.
    Prolongement retenu seulement si le texte trouvé se termine par un blanc ou par le bord de la zone."""
    bx1, by1, bx2, by2 = box
    stack = np.stack(edge_maps)
    _, zone_h, zone_w = stack.shape
    text_h = by2 - by1
    if text_h < 6:
        return bx1, bx2
    moving = stack & ~fixed  # cadre et filets fixes : ni du texte qui change, ni du bruit
    grow = max(3, text_h // 6)
    column = moving[:, by1:by2, :].any(axis=1).astype(np.uint8)
    if text_h < _SMALL_TEXT_H:
        # P1-825 : petit bandeau (texte de 16 px sur une image de 540) : la tolérance de ± 1 px du plan fixe recouvre les
        # traits des chiffres qui changent ; ceux-ci sont cherchés sur les contours exactement fixes.
        exact = stack.mean(axis=0) >= _REFINE_EDGE_SHARE
        column = (stack[:, by1:by2, :] & ~exact[by1:by2, :]).any(axis=1).astype(np.uint8)
    share = cv2.dilate(column, np.ones((1, 2 * grow + 1), np.uint8)).mean(axis=0) >= _CHANGING_TEXT_SHARE
    still = fixed[by1:by2, :].any(axis=0)  # texte fixe à la suite (chiffre du score qui n'a pas encore changé)
    max_gap = max(12, int(1.5 * text_h))
    limit = int(_CHANGING_TEXT_MAX_SHARE * frame_width)
    # Une colonne de texte a un fond calme au-dessus et au-dessous d'elle : hors du cadre (bandeau d'une ligne sur
    # l'eau, sur une plaque) ou juste à l'intérieur (chrono centré à côté d'un score sur deux lignes, plaque entourée
    # d'un public qui défile). Une colonne de public a des contours sur toute sa hauteur : jamais du texte.
    outer, inner = max(4, text_h // 3), max(2, text_h // 10)

    def quiet(*bands) -> np.ndarray:
        result = np.zeros(zone_w, bool)
        zones = [moving[:, a:b, :] for a, b in bands if b - a >= 2]
        if len(zones) == len(bands):
            noise = [cv2.blur(z.mean(axis=(0, 1)).astype(np.float32).reshape(1, -1), (5, 1))[0] for z in zones]
            result = np.logical_and.reduce([n <= _CHANGING_TEXT_MAX_NOISE for n in noise])
        return result

    calm = (quiet((max(0, by1 - outer), max(0, by1 - 1)), (min(zone_h, by2 + 1), min(zone_h, by2 + outer)))
            | quiet((by1 + 1, by1 + 1 + inner), (by2 - 1 - inner, by2 - 1)))
    share, still = share & calm, still & calm

    def reach(start: int, step: int) -> int:
        last, pos, changing = start, start, False
        while 0 <= pos < zone_w and abs(pos - last) <= max_gap:
            if share[pos] or still[pos]:
                if abs(pos - start) > limit:
                    return start  # texture continue (décor), pas un mot
                last, changing = pos, changing or bool(share[pos])
            pos += step
        return last if changing else start

    return (min(bx1, reach(max(bx1 - 1, 0), -1)), max(bx2, reach(min(bx2, zone_w - 1), 1) + 1))


# P1-1573 : une image est « sans l’incrustation » quand moins de cette part des contours fixes (présents sur au moins
# la moitié des images) s'y retrouvent (± 1 px).
_OVERLAY_PRESENT_SHARE = 0.6


def _frames_with_overlay(frames: list[np.ndarray], zone_px: tuple[int, int, int, int]) -> list[np.ndarray]:
    """P1-1573 : images de la zone où l'incrustation est affichée. Un bandeau retiré pendant une pause, un ralenti ou
    un plan de coupe (fond noir ou décor seul) sur plus de 20 % des images échantillonnées empêchait la règle « contour
    fixe sur ≥ 80 % des images » de voir les bords du bandeau : la zone n'était plus recadrée ni reconnue comme coupée,
    et la zone « haut large » (0–72 %) coupait le chrono « Q1 1:3 » → aucun chrono lu de toute la vidéo. L'incrustation
    = contours présents sur au moins la moitié des images ; une image qui n’en garde pas 60 % ne la montre pas (le seul
    cadre du bandeau vidé n’y suffit pas) et est écartée du recadrage, si au moins la moitié des images (et 3) restent.
    Bandeau toujours affiché : rien ne change."""
    x1, y1, x2, y2 = zone_px
    maps = []
    for frame in frames:
        roi = frame[y1:y2, x1:x2]
        if roi.size == 0:
            return frames
        maps.append(cv2.Canny(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), 80, 180) > 0)
    if len(maps) < 6:
        return frames
    counts = np.sum(np.stack(maps), axis=0)
    core = counts >= int(math.ceil(len(maps) * 0.5))
    total = int(core.sum())
    if total < _REFINE_MIN_SPECK_PX:
        return frames
    keep = []
    for frame, edges in zip(frames, maps):
        near = cv2.dilate(edges.astype(np.uint8), _TOL_KERNEL) > 0
        if float(np.count_nonzero(near & core)) / total >= _OVERLAY_PRESENT_SHARE:
            keep.append(frame)
    if len(keep) == len(frames) or len(keep) < max(3, int(math.ceil(len(frames) * 0.5))):
        return frames
    return keep


def _refine_overlay_rect_info(frames: list[np.ndarray], rect: tuple[float, float, float, float]
                              ) -> tuple[tuple[float, float, float, float], bool]:
    """Comme ``_refine_overlay_rect`` ; renvoie aussi ``cut`` = l'incrustation fixe touche un bord intérieur de la
    zone (zone « haut gauche » 0–42 % qui coupe un bandeau en ligne au milieu du score, P1-551)."""
    if len(frames) < 3:
        return rect, False
    h, w = frames[0].shape[:2]
    x, y, rw, rh = rect
    x1, y1 = int(x * w), int(y * h)
    x2, y2 = max(x1 + 1, int((x + rw) * w)), max(y1 + 1, int((y + rh) * h))
    frames = _frames_with_overlay([f for f in frames if f.shape[:2] == (h, w)], (x1, y1, x2, y2))
    counts = None
    counts_tol = None
    grays = []
    edge_maps = []
    used = 0
    for frame in frames:
        if frame.shape[:2] != (h, w):
            continue
        roi = frame[y1:y2, x1:x2]
        if roi.size == 0:
            return rect, False
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 80, 180) > 0
        counts = edges.astype(np.uint16) if counts is None else counts + edges
        edge_maps.append(edges)
        near = cv2.dilate(edges.astype(np.uint8), _TOL_KERNEL) > 0
        counts_tol = near.astype(np.uint16) if counts_tol is None else counts_tol + near
        grays.append(gray)
        used += 1
    if counts is None or used < 3:
        return rect, False
    persistent = (counts >= max(3, int(math.ceil(used * _REFINE_EDGE_SHARE)))).astype(np.uint8)
    n0, labels0, stats0, _ = cv2.connectedComponentsWithStats(persistent, connectivity=8)
    small = [i for i in range(1, n0) if stats0[i, cv2.CC_STAT_AREA] < _REFINE_MIN_SPECK_PX]
    if small:
        persistent[np.isin(labels0, small)] = 0
    if not persistent.any():
        return rect, False
    # Relie les lettres d'un même mot / d'une même incrustation ; ignore les points isolés du décor.
    kx = max(9, int(round(w * 0.012)))
    ky = max(5, int(round(h * 0.008)))
    merged = cv2.dilate(persistent, cv2.getStructuringElement(cv2.MORPH_RECT, (kx, ky)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
    if n <= 1:
        return rect, False
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = [i + 1 for i, a in enumerate(areas) if a >= areas.max() * _REFINE_MIN_COMPONENT_SHARE]
    # Cadre des contours fixes eux-mêmes (pas de la dilatation, qui déborderait sur le décor).
    ys, xs = np.nonzero(persistent.astype(bool) & np.isin(labels, keep))
    if xs.size == 0:
        return rect, False
    bx1, by1, bx2, by2 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    bx1, bx2 = _extend_to_changing_text(edge_maps, counts_tol >= max(3, int(math.ceil(used * _REFINE_EDGE_SHARE))),
                                        (bx1, by1, bx2, by2), w)
    cut = _overlay_continues_outside(frames, (x1, y1, x2, y2), (bx1, by1, bx2, by2), (w, h), used)
    pad_x = max(24, int(round(w * 0.03)))
    pad_y = max(12, int(round(h * 0.02)))
    px1, py1 = max(0, bx1 - pad_x), max(0, by1 - pad_y)
    px2, py2 = min(x2 - x1, bx2 + pad_x), min(y2 - y1, by2 + pad_y)
    # P1-551 : incrustation ENCADRÉE (bord du bandeau = ligne de contour fixe sur ≥ 60 % de sa largeur / hauteur) :
    # la marge au-delà de ce bord ne rapporte que du décor (public peu contrasté, que l'écart-type ne retire pas) et
    # Tesseract en tirait des « | | | » et de faux nombres. Le chrono est à l'intérieur du cadre : pas de marge.
    # Le bord d'un cadre oscille d'un pixel d'une image à l'autre (bruit, compression) : contours tolérés à ± 1 px.
    tol = counts_tol >= max(3, int(math.ceil(used * _REFINE_EDGE_SHARE)))
    rows = [r for r in range(py1, by1 + 1) if tol[r, bx1:bx2].mean() >= _FRAME_LINE_SHARE]
    if rows:
        py1 = rows[0]
    rows = [r for r in range(by2 - 1, py2) if tol[r, bx1:bx2].mean() >= _FRAME_LINE_SHARE]
    if rows:
        py2 = rows[-1] + 1
    cols = [c for c in range(px1, bx1 + 1) if tol[by1:by2, c].mean() >= _FRAME_LINE_SHARE]
    if cols:
        px1 = cols[0]
    cols = [c for c in range(bx2 - 1, px2) if tol[by1:by2, c].mean() >= _FRAME_LINE_SHARE]
    if cols:
        px2 = cols[-1] + 1
    # La marge ne doit pas rapporter le décor qui bouge : on retire les colonnes / lignes de marge dont l'écart-type
    # temporel médian est élevé (public qui défile). Le cadre des contours fixes n'est jamais entamé ; une marge sur
    # un fond stable (eau, incrustation sans cadre) est gardée pour les secondes du chrono.
    motion = np.stack(grays).astype(np.float32).std(axis=0)
    while px1 < bx1 and float(np.median(motion[py1:py2, px1])) > _REFINE_MOVING_STD:
        px1 += 1
    while px2 > bx2 and float(np.median(motion[py1:py2, px2 - 1])) > _REFINE_MOVING_STD:
        px2 -= 1
    while py1 < by1 and float(np.median(motion[py1, px1:px2])) > _REFINE_MOVING_STD:
        py1 += 1
    while py2 > by2 and float(np.median(motion[py2 - 1, px1:px2])) > _REFINE_MOVING_STD:
        py2 -= 1
    rx, ry, rx2, ry2 = x1 + px1, y1 + py1, x1 + px2, y1 + py2
    if (rx2 - rx) * (ry2 - ry) >= _REFINE_MAX_AREA_SHARE * (x2 - x1) * (y2 - y1):
        return rect, cut
    if (rx2 - rx) < 16 or (ry2 - ry) < 10:
        return rect, cut
    return (round(rx / w, 4), round(ry / h, 4), round((rx2 - rx) / w, 4), round((ry2 - ry) / h, 4)), cut


def _inside_share(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """Part de la surface de ``a`` comprise dans ``b`` (rectangles x, y, l, h)."""
    ix = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    area = a[2] * a[3]
    return (ix * iy / area) if area > 0 else 1.0


_TALLER_ZONE_H = 0.32


def _taller_zone(frames: list[np.ndarray], zone: tuple[float, float, float, float]
                 ) -> tuple[float, float, float, float] | None:
    """P2-1285 : zone du haut (ou du bas) agrandie vers le centre de l'image jusqu'à ``_TALLER_ZONE_H`` ; renvoie le
    cadre recadré de l'incrustation si elle n'y est plus coupée, sinon None (zone d'origine gardée)."""
    x, y, w, h = zone
    if h >= _TALLER_ZONE_H:
        return None
    if y <= 0.0:
        bigger = (x, 0.0, w, _TALLER_ZONE_H)
    elif y + h >= 0.999:
        bigger = (x, 1.0 - _TALLER_ZONE_H, w, _TALLER_ZONE_H)
    else:
        return None
    rect, cut = _refine_overlay_rect_info(frames, bigger)
    if cut or rect == bigger:
        return None
    return rect


def _wider_zone(frames: list[np.ndarray], zone: tuple[float, float, float, float]
                ) -> tuple[float, float, float, float] | None:
    """P1-1454 : zone du haut (ou du bas) élargie à toute la largeur de l'image ; renvoie le cadre recadré de
    l'incrustation si elle n'y est plus coupée, sinon None (zone d'origine gardée)."""
    x, y, w, h = zone
    if x <= 0.0 and w >= 0.999:
        return None
    bigger = (0.0, y, 1.0, h)
    rect, cut = _refine_overlay_rect_info(frames, bigger)
    if cut or rect == bigger:
        return None
    return rect


def _scoreboard_candidates(frames: list[np.ndarray]) -> list[ScoreboardCandidate]:
    if not frames:
        return []
    sample = frames[: min(40, len(frames))]
    accum = {name: [] for name in _SCOREBOARD_REGIONS}
    for frame in sample:
        for name, rect in _SCOREBOARD_REGIONS.items():
            accum[name].append(_region_score(frame, rect))
    ranked = []
    for name, values in accum.items():
        rect = _SCOREBOARD_REGIONS[name]
        if len(sample) >= 3:
            score = _persistent_region_score(sample, rect)
        else:
            score = float(np.mean(values)) if values else 0.0
        ranked.append(ScoreboardCandidate(name, *rect, round(score, 3)))
    ranked.sort(key=lambda x: x.score, reverse=True)
    if len(sample) < 3:
        return ranked[:3]
    # P2-548 : zones recadrées sur l'incrustation fixe ; une zone recadrée contenue (≥ 80 %) dans une zone déjà
    # retenue (même incrustation, ou un bout de celle-ci) n'est pas relue : la zone suivante prend sa place.
    # P1-551 : une zone qui COUPE l'incrustation (bandeau en ligne « Q1 7:28  28  CNM 1 0 GWP » coupé au milieu du
    # score par la zone « haut gauche ») est remplacée par une zone non coupée qui la contient (« haut large ») :
    # lue coupée, elle donnait « Q1 7:28 28 CNM 1 » → faux 28–1 à chaque image.
    refined = {c.name: _refine_overlay_rect_info(sample, (c.x, c.y, c.w, c.h)) for c in ranked}
    top: list[ScoreboardCandidate] = []
    for cand in ranked:
        rect, cut = refined[cand.name]
        name = cand.name
        if cut:
            area = rect[2] * rect[3]
            containers = [(other.name, orect) for other in ranked
                          for orect, ocut in [refined[other.name]]
                          if other.name != cand.name and not ocut and orect[2] * orect[3] > area
                          and _inside_share(rect, orect) >= 0.8]
            if containers:
                # La plus petite zone non coupée qui contient l'incrustation.
                name, rect = min(containers, key=lambda nr: nr[1][2] * nr[1][3])
            else:
                # P2-1285 : bandeau sur TROIS lignes (« GRA 3 » / « LIL 1 » / « Q2 2:09 ») plus haut que les zones
                # (20 % de l'image) : la ligne du chrono était coupée, aucune autre zone ne le contenait → 0 lecture du
                # score. La zone est agrandie vers l'intérieur de l'image (jusqu'à 32 %) ; gardée seulement si
                # l'incrustation n'y est plus coupée.
                taller = _taller_zone(sample, (cand.x, cand.y, cand.w, cand.h))
                if taller is not None:
                    rect = taller
                else:
                    # P1-1454 : bandeau CENTRÉ plus large que la zone « haut centre » (24–76 %) et que la zone
                    # « haut large » (0–72 %) : coupé des deux côtés (« ANVILLE1-OLILLE Q1 7: »), les secondes du chrono
                    # jamais lues. La zone est élargie à toute la largeur ; gardée seulement si le bandeau n'y est plus
                    # coupé.
                    wider = _wider_zone(sample, (cand.x, cand.y, cand.w, cand.h))
                    if wider is not None:
                        rect = wider
        if any(_inside_share(rect, (k.x, k.y, k.w, k.h)) >= 0.8 for k in top):
            continue
        top.append(ScoreboardCandidate(name, *rect, cand.score))
        if len(top) == 3:
            break
    return top


def _group_windows(samples: list[FrameSignal], interval: float, threshold: float = 0.42,
                   duration: float | None = None) -> list[dict[str, float]]:
    """Fenêtres de jeu probables ; P1-325 : bornées à la durée de la vidéo quand elle est connue (une fenêtre
    « 00:00 → 00:20 · 20,8 s » sur une vidéo de 20 s dépassait la vidéo d'une demi-période d'échantillonnage)."""
    active = [s for s in samples if s.active_score >= threshold]
    if not active:
        return []
    gap_limit = max(4.0, interval * 1.75)
    groups: list[list[FrameSignal]] = [[active[0]]]
    for sample in active[1:]:
        if sample.second - groups[-1][-1].second <= gap_limit:
            groups[-1].append(sample)
        else:
            groups.append([sample])
    windows = []
    half = interval / 2.0
    for group in groups:
        start = max(0.0, group[0].second - half)
        end = group[-1].second + half
        if duration and duration > 0:
            end = min(end, float(duration))
        confidence = float(np.mean([g.active_score for g in group]))
        windows.append({
            "start": round(start, 2),
            "end": round(end, 2),
            "duration": round(max(0.0, end - start), 2),
            "confidence": round(confidence, 3),
        })
    return windows


# P1-378 : mouvement minimal (écart moyen d'environ 0,55 niveau de gris entre deux images échantillonnées) pour parler
# d'« activité visuelle ». Sans ce seuil, une image fixe d'eau (plan figé, mire, pause) suffisait : le score d'action
# gardait 0,34 × présence d'eau, et le rapport affichait « Forte activité visuelle détectée » sur une vidéo immobile.
MIN_MOTION_FOR_MOMENT = 0.01


def _interesting_moments(samples: list[FrameSignal], limit: int = 10, separation: float = 8.0) -> list[dict[str, Any]]:
    ranked = sorted(samples, key=lambda s: s.action_score, reverse=True)
    chosen: list[FrameSignal] = []
    for sample in ranked:
        if sample.active_score < 0.34:
            continue
        if sample.motion_score < MIN_MOTION_FOR_MOMENT:
            continue
        if any(abs(sample.second - other.second) < separation for other in chosen):
            continue
        chosen.append(sample)
        if len(chosen) >= limit:
            break
    chosen.sort(key=lambda s: s.second)
    return [{
        "second": round(s.second, 2),
        "score": round(s.action_score, 3),
        "reason": "forte activité visuelle — candidat à vérifier (humain ou modèle)",
    } for s in chosen]


def _classify_video_type(duration: float, scene_cut_rate: float, active_seconds: float,
                         avg_motion: float | None = None) -> tuple[str, str]:
    # P3-381 : vidéo sans mouvement mesurable (plan figé, mire, pause, diaporama sans transition) : ni extrait de jeu ni
    # match — on le dit, avec une confiance faible, au lieu de « Extrait court (probable) · Confiance modérée ».
    if avg_motion is not None and avg_motion < MIN_MOTION_FOR_MOMENT:
        return "still_video_candidate", "LOW"
    if duration < 180:
        return "short_clip_candidate", "MODERATE"
    if duration < 1800 and scene_cut_rate >= 0.18:
        return "highlights_candidate", "LOW"
    if duration >= 2700 and active_seconds >= 900:
        return "full_match_candidate", "MODERATE"
    if duration >= 1200:
        return "partial_or_full_match_candidate", "LOW"
    return "unknown", "LOW"


def _create_contact_sheet(frames: list[tuple[float, np.ndarray]], out_dir: Path) -> str:
    if not frames:
        return ""
    out_dir.mkdir(parents=True, exist_ok=True)
    selected = frames
    if len(selected) > 12:
        idx = np.linspace(0, len(selected) - 1, 12).astype(int)
        selected = [selected[i] for i in idx]
    thumb_w, thumb_h = 320, 180
    thumbs = []
    for second, frame in selected:
        thumb = cv2.resize(frame, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)
        cv2.rectangle(thumb, (0, 0), (110, 26), (0, 0, 0), -1)
        m, s = divmod(int(second), 60)
        cv2.putText(thumb, f"{m:02d}:{s:02d}", (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        thumbs.append(thumb)
    cols = 3
    rows = math.ceil(len(thumbs) / cols)
    canvas = np.zeros((rows * thumb_h, cols * thumb_w, 3), dtype=np.uint8)
    for i, thumb in enumerate(thumbs):
        y, x = divmod(i, cols)
        canvas[y * thumb_h:(y + 1) * thumb_h, x * thumb_w:(x + 1) * thumb_w] = thumb
    filename = f"vision_contact_{uuid.uuid4().hex}.jpg"
    target = out_dir / filename
    if not cv2.imwrite(str(target), canvas, [cv2.IMWRITE_JPEG_QUALITY, 88]):
        raise VisionBaselineError("Unable to write vision contact sheet.")
    return filename


SEQUENTIAL_MAX_GAP_S = 4.0


class _ForwardFrameReader:
    """P3-91 : échantillons rapprochés lus en avançant (``grab``) au lieu d'un ``set(POS_MSEC)`` par échantillon.

    Chaque recherche redécode depuis l'image clé précédente (GOP de 10 s = jusqu'à 250 images) : mesuré 93 % du temps
    de ``scan_local_video`` (vidéo 4 min, un échantillon toutes les 2 s). Quand la cible est au plus
    ``SEQUENTIAL_MAX_GAP_S`` devant la dernière image décodée, on avance image par image jusqu'à la première image
    dont l'horodatage atteint la cible (même règle que la recherche d'OpenCV : mêmes images, vérifié) ; sinon, ou en
    cas d'échec, recherche classique (``read_frame_at``)."""

    def __init__(self, path, cap, fps: float):
        self.path = path
        self.cap = cap
        self.frame_ms = 1000.0 / max(float(fps or 0.0), 1.0)
        self.last_ms: float | None = None  # horodatage de la dernière image décodée par ``cap``, si connu

    def _seek_read(self, second: float):
        frame = read_frame_at(self.path, second, self.cap)
        self.last_ms = None
        if frame is not None:
            try:
                self.last_ms = float(self.cap.get(cv2.CAP_PROP_POS_MSEC))
            except Exception:
                self.last_ms = None
        return frame

    def read(self, second: float):
        target_ms = max(0.0, float(second)) * 1000.0
        if self.last_ms is None or target_ms <= self.last_ms + 0.5 \
                or target_ms - self.last_ms > SEQUENTIAL_MAX_GAP_S * 1000.0:
            return self._seek_read(second)
        try:
            guard = int((target_ms - self.last_ms) / max(self.frame_ms, 1.0)) + 8
            while self.last_ms < target_ms - 0.5:
                if guard <= 0 or not self.cap.grab():
                    return self._seek_read(second)
                self.last_ms = float(self.cap.get(cv2.CAP_PROP_POS_MSEC))
                guard -= 1
            ok, frame = self.cap.retrieve()
            if not ok or frame is None or getattr(frame, "size", 0) == 0:
                return self._seek_read(second)
            return frame
        except Exception:
            return self._seek_read(second)


def scan_local_video(video_path: Path, evidence_dir: Path, target_samples: int = 180) -> VideoScanResult:
    """Scan a local video only after verifying real timeline readability.

    Unreliable WebM/MOV/VFR sources are remuxed or transcoded into a temporary
    analysis copy.  The original upload is never modified.
    """
    video_path = Path(video_path)
    evidence_dir = Path(evidence_dir)
    if not video_path.exists():
        raise VisionBaselineError("Video file does not exist.")

    cache_dir = evidence_dir / "_normalized_video" / video_path.stem
    analysis_path, media_info = normalize_browser_capture(video_path, cache_dir, fast_analysis=True)
    if not media_info.get("decode_ok"):
        raise VisionBaselineError(
            "Video metadata is present but frames cannot be decoded/searched reliably. "
            "Try an MP4 H.264 export or verify that FFmpeg is installed."
        )

    probe = ffprobe_video(analysis_path)
    cap = cv2.VideoCapture(str(analysis_path))
    if not cap.isOpened():
        raise VisionBaselineError("OpenCV cannot open the verified analysis video.")
    try:
        cap_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        cap_frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        cap_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)

        fps = float(probe.get("fps") or cap_fps or 0.0)
        width = int(probe.get("width") or cap_width or 0)
        height = int(probe.get("height") or cap_height or 0)
        duration = float(probe.get("duration") or 0.0)
        if duration <= 0 and cap_fps > 0 and cap_frame_count > 0:
            duration = cap_frame_count / cap_fps
        if duration <= 0:
            raise VisionBaselineError("Video duration could not be determined after normalization.")
        if fps <= 0:
            fps = cap_fps if cap_fps > 0 else 12.0
        frame_count = cap_frame_count if cap_frame_count > 0 else max(1, int(round(duration * fps)))

        sample_count = max(8, min(int(target_samples), max(8, int(duration / 2))))
        interval = max(0.5, duration / sample_count)
        end_second = max(0.0, duration - max(0.25, 3.0 / max(fps, 1.0)))
        times = np.linspace(0.0, end_second, sample_count)

        reader = _ForwardFrameReader(analysis_path, cap, fps)
        signals: list[FrameSignal] = []
        raw_frames: list[np.ndarray] = []
        contact_frames: list[tuple[float, np.ndarray]] = []
        prev_gray = None
        prev_hist = None
        for idx, second in enumerate(times):
            frame = reader.read(float(second))
            if frame is None:
                continue
            analysis = frame
            if frame.shape[1] > 960:
                scale = 960.0 / frame.shape[1]
                analysis = cv2.resize(frame, (960, max(1, int(frame.shape[0] * scale))), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(analysis, cv2.COLOR_BGR2GRAY)
            hist = _histogram(analysis)
            pool = _pool_ratio(analysis)
            motion = _motion(prev_gray, gray)
            scene = _scene_change(prev_hist, hist)
            water_component = _clamp((pool - 0.12) / 0.58)
            active = _clamp(0.58 * water_component + 0.32 * motion + 0.10 * (1.0 - scene))
            action = _clamp(0.46 * motion + 0.34 * active + 0.20 * scene)
            signals.append(FrameSignal(
                round(float(second), 3), round(pool, 4), round(motion, 4),
                round(scene, 4), round(active, 4), round(action, 4),
            ))
            if len(raw_frames) < 40:
                raw_frames.append(analysis.copy())
            if idx % max(1, sample_count // 12) == 0:
                contact_frames.append((float(second), analysis.copy()))
            prev_gray = gray
            prev_hist = hist

        minimum_decoded = max(4, int(math.ceil(sample_count * 0.55)))
        if len(signals) < minimum_decoded:
            raise VisionBaselineError(
                f"Video opened but only {len(signals)}/{sample_count} requested frames were decoded. "
                "Analysis stopped instead of publishing incomplete AI evidence."
            )

        avg_pool = float(np.mean([s.pool_ratio for s in signals]))
        avg_motion = float(np.mean([s.motion_score for s in signals]))
        scene_cut_rate = float(np.mean([1.0 if s.scene_change >= 0.35 else 0.0 for s in signals]))
        windows = _group_windows(signals, interval, duration=duration)
        active_seconds = min(duration, float(sum(w["duration"] for w in windows)))
        video_type, type_conf = _classify_video_type(duration, scene_cut_rate, active_seconds, avg_motion)
        if video_type == "still_video_candidate":
            # P1-531 : la limite ci-dessous dit « aucune fenêtre de jeu n'est proposée » ; une fenêtre « active » tirée de
            # la seule couleur de l'eau (« Fenêtre de jeu actif · 90 s » sur un plan figé) la contredisait.
            windows, active_seconds = [], 0.0
        candidates = _scoreboard_candidates(raw_frames)
        # P2-2631 (sonde 703) : plan figé dont l'image change d'un coup (bandeau retiré pendant une pause) : la limite dit « ni
        # aucun moment d'action n'est proposé », mais ces sauts d'image devenaient des « Action non classée candidate — Forte
        # activité visuelle détectée » (page résultat, galerie) : même règle que les fenêtres (P1-531).
        moments = [] if video_type == "still_video_candidate" else _interesting_moments(signals)
        contact_sheet = _create_contact_sheet(contact_frames, evidence_dir)
        limitations = [
            "Analyse visuelle de base non entraînée : ce n'est pas un détecteur d'événements de water-polo.",
            "Les fenêtres de jeu actif sont heuristiques et ne sont pas les limites officielles des quarts-temps.",
            "Les zones du tableau d'affichage ne sont que des candidates ; aucune lecture du score ou du chrono n'est faite à ce stade.",
            "Identité des joueuses, ballon, passes, tirs, buts, coups de sifflet et exclusions ne sont pas déduits par cette analyse.",
            "Aucun système tactique ne doit être conclu à partir de ces seuls signaux visuels.",
        ]
        if video_type == "still_video_candidate":
            limitations.append(
                "Aucun mouvement mesurable dans la vidéo (image figée ou quasi figée) : aucune fenêtre de jeu ni aucun "
                "moment d'action n'est proposé ; vérifier que le bon fichier a été importé."
            )
        if media_info.get("normalization") not in {"not_needed", "unknown"}:
            limitations.append(
                f"L'analyse a utilisé une copie dérivée lisible image par image ({media_info.get('normalization')}) ; le fichier importé d'origine est conservé."
            )
        return VideoScanResult(
            duration_seconds=round(duration, 3), fps=round(fps, 3), width=width, height=height,
            frame_count=frame_count, sample_interval_seconds=round(interval, 3), samples=signals,
            video_type=video_type, video_type_confidence=type_conf, active_windows=windows,
            interesting_moments=moments, scoreboard_candidates=candidates,
            avg_pool_ratio=round(avg_pool, 4), avg_motion_score=round(avg_motion, 4),
            scene_cut_rate=round(scene_cut_rate, 4), active_seconds_estimate=round(active_seconds, 2),
            contact_sheet_file=contact_sheet, limitations=limitations,
        )
    finally:
        cap.release()
