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


# P1-409 : cadence variable (VFR). Le Tracking 3D (``tracking3d/pipeline.py``, ``tracking3d/autocalib.py``) date chaque
# image par « numéro / images par seconde » ; sur une vidéo à cadence variable (enregistrement d'écran, certains
# téléphones, parties assemblées de cadences différentes) cet instant s'écarte de l'instant réel lu par le lecteur
# (mesuré : 4 à 6 s d'écart au milieu d'une vidéo de 30 s alternant 30 et 5 i/s) → segment analysé décalé, passes et
# tirs datés à côté de l'action. Au-delà de ``VFR_MAX_DRIFT_S`` la copie importée est réencodée à cadence FIXE (même
# nombre moyen d'images par seconde) ; si c'est impossible, l'analyse est refusée avec la raison (jamais d'instants faux).
VFR_MAX_DRIFT_S = 0.5


def packet_times(path: Path, timeout: float = 300) -> list[float] | None:
    """Instants (s) de présentation des images du flux vidéo, triés, lus SANS décodage (``-f framemd5`` sur une copie
    de flux : rapide, ffmpeg seul suffit — pas de ffprobe sur le serveur). None si illisible."""
    from services.media import ffmpeg_executable
    ffmpeg = ffmpeg_executable()
    if not ffmpeg:
        return None
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(path), "-map", "0:v:0",
                              "-c", "copy", "-f", "framemd5", "-"], capture_output=True, text=True,
                             timeout=timeout, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    num, den, times = 1, 1, []
    for line in out.splitlines():
        if line.startswith("#tb 0:"):
            try:
                num, den = (int(x) for x in line.split(":", 1)[1].strip().split("/"))
            except ValueError:
                return None
        elif line and not line.startswith("#"):
            cols = [c.strip() for c in line.split(",")]
            if len(cols) >= 3 and cols[0] == "0":
                try:
                    times.append(int(cols[2]) * num / den)
                except ValueError:
                    continue
    return sorted(times) or None


def frame_index_drift(times: list[float], fps: float) -> float:
    """Plus grand écart (s) entre l'instant réel de chaque image et « numéro / fps » (instant utilisé par le suivi)."""
    if not times or not fps or fps <= 0:
        return 0.0
    t0 = times[0]
    return max(abs((t - t0) - i / fps) for i, t in enumerate(times))


def ensure_constant_frame_rate(path: Path, timeout: float = 3600) -> dict:
    """Réencode EN PLACE à cadence fixe une copie importée dont la cadence variable fausserait les instants du suivi.

    Renvoie ``{"derive_s": float | None, "convertie": bool, "chemin": Path}`` (``chemin`` peut changer d'extension :
    la copie fixe est toujours en .mp4). Lève ValueError si la dérive dépasse le seuil et que la conversion échoue."""
    import cv2
    path = Path(path)
    cap = cv2.VideoCapture(str(path))
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) if cap.isOpened() else 0.0
    finally:
        cap.release()
    times = packet_times(path)
    if not times or fps <= 0 or not math.isfinite(fps):
        return {"derive_s": None, "convertie": False, "chemin": path}  # non mesurable : rien n'est inventé ni modifié
    drift = frame_index_drift(times, fps)
    if drift <= VFR_MAX_DRIFT_S:
        return {"derive_s": drift, "convertie": False, "chemin": path}
    from services.media import ffmpeg_executable
    ffmpeg = ffmpeg_executable()
    span = times[-1] - times[0]
    rate = (len(times) - 1) / span if span > 0 else fps
    rate = min(60.0, max(1.0, round(rate, 3)))
    fixed = path.with_name(path.stem + "_cfr.mp4")
    err = None
    try:
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-map", "0:v:0",
                        "-map", "0:a:0?", "-fps_mode", "cfr", "-r", f"{rate:g}", "-c:v", "libx264", "-preset",
                        "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart",
                        str(fixed)], capture_output=True, timeout=timeout, check=True)
    except (subprocess.SubprocessError, OSError, TypeError) as e:
        err = e
    if err is None and fixed.exists():
        new_times = packet_times(fixed)
        cap = cv2.VideoCapture(str(fixed))
        try:
            new_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) if cap.isOpened() else 0.0
        finally:
            cap.release()
        if new_times and frame_index_drift(new_times, new_fps) <= VFR_MAX_DRIFT_S:
            target = path.with_suffix(".mp4")
            fixed.replace(target)
            if target != path:
                path.unlink(missing_ok=True)
            return {"derive_s": drift, "convertie": True, "chemin": target}
    fixed.unlink(missing_ok=True)
    ecart = f"{drift:.1f}".replace(".", ",")
    raise ValueError(f"vidéo à cadence d'images variable (écart jusqu'à {ecart} s entre le numéro d'image et "
                     "l'instant réel) et conversion à cadence fixe impossible : les instants seraient faux. "
                     "Réexporter la vidéo à cadence fixe (ex. 25 ou 30 images/s) puis la réimporter.")
