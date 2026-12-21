"""Nombre d'images d'une vidéo lu par OpenCV, sans valeur absurde (P2-201).

Un enregistrement de navigateur / d'écran sans durée ni index (WebM de MediaRecorder) donne un nombre d'images
NÉGATIF (≈ −2,3·10¹⁷) ou non fini : il est traité comme « inconnu » (None), jamais comme une durée négative.
"""
from __future__ import annotations

import math

MAX_DURATION_S = 24 * 3600


def frame_count(cap, fps: float) -> int | None:
    """Nombre d'images si vraisemblable (durée de 0 à 24 h), sinon None."""
    import cv2
    try:
        frames, fps = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0), float(fps or 0)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(frames) and math.isfinite(fps)) or frames <= 0 or fps <= 0:
        return None
    return int(frames) if frames / fps <= MAX_DURATION_S else None


def duration_s(cap, fps: float) -> float | None:
    n = frame_count(cap, fps)
    return n / float(fps) if n else None
