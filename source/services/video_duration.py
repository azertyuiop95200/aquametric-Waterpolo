"""Durée d'une vidéo lue par OpenCV, et réparation des enregistrements sans durée (P2-199).

Un enregistrement de navigateur / d'écran (WebM de MediaRecorder, flux écrit « en direct ») n'a ni durée ni index :
OpenCV renvoie alors un nombre d'images NÉGATIF (≈ −2,3·10¹⁷) et la durée calculée devenait −9·10¹⁵ s, ce qui
cassait le choix du segment à analyser. Une copie de flux ffmpeg (``-c copy``, sans réencodage, quelques secondes)
réécrit la durée et l'index. Si la durée reste inconnue, elle vaut 0 (« inconnue ») : jamais une valeur inventée.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

MAX_DURATION_S = 24 * 3600


def plausible_duration(fps, frames) -> float | None:
    """Durée en secondes si le couple (images/s, nombre d'images) est vraisemblable, sinon None."""
    try:
        fps, frames = float(fps), float(frames)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(fps) and math.isfinite(frames)) or fps <= 0 or frames <= 0:
        return None
    seconds = frames / fps
    return seconds if 0 < seconds <= MAX_DURATION_S else None


def opencv_duration(path: Path) -> float | None:
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return None
        return plausible_duration(cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        cap.release()


def ensure_known_duration(path: Path, timeout: float = 600) -> bool:
    """Réécrit EN PLACE (copie de flux, sans perte) une vidéo dont OpenCV ne connaît pas la durée.

    À n'utiliser que sur une copie importée (jamais sur le fichier original de l'utilisateur). Renvoie True si la
    durée est connue à la fin. Toute erreur laisse le fichier d'origine intact."""
    path = Path(path)
    if opencv_duration(path) is not None:
        return True
    from services.media import ffmpeg_executable
    ffmpeg = ffmpeg_executable()
    if not ffmpeg:
        return False
    fixed = path.with_name(path.stem + "_duree" + path.suffix)
    try:
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?",
                        "-c", "copy", str(fixed)], capture_output=True, timeout=timeout, check=True)
    except (subprocess.SubprocessError, OSError):
        fixed.unlink(missing_ok=True)
        return False
    if fixed.exists() and opencv_duration(fixed) is not None:
        fixed.replace(path)
        return True
    fixed.unlink(missing_ok=True)
    return False
