"""P1-359 : une vidéo importée donne-t-elle au moins une image décodable ?

Sert à n'autoriser le remplacement du fichier importé que lorsqu'il est réellement illisible (fichier corrompu,
export incomplet, faux .mp4) : aucun instant codé ni candidat n'a pu être relevé sur un tel fichier, le remplacer
ne décale donc rien. Une vidéo lisible n'est jamais remplacée par cette voie (ses instants codés, son suivi et ses
candidats s'y rapportent)."""
from __future__ import annotations

from pathlib import Path

FRAMES_TRIED = 12


def video_decodes(path: Path) -> bool:
    """True si OpenCV lit au moins une image non vide dans les premières images du fichier."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        return False
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return False
        for _ in range(FRAMES_TRIED):
            ok, frame = cap.read()
            if ok and frame is not None and getattr(frame, "size", 0):
                return True
        return False
    finally:
        cap.release()


def refused_at_import(path: Path) -> bool:
    """P2-1254 : True si un fichier importé est à refuser tout de suite comme illisible.

    Lisible par OpenCV → accepté. Sinon accepté seulement s'il sera CONVERTI à l'import (``needs_conversion`` :
    .mkv, .avi, codec non lu par les navigateurs…) et que ffprobe y trouve une piste vidéo : la conversion ffmpeg
    peut le rendre lisible, le refuser ici retirerait une capacité. Un faux .mp4 / export incomplet (aucune piste
    vidéo connue de ffprobe, aucune image lue) est refusé.

    P2-1256 : un fichier dont le début se lit mais dont la FIN n'est plus décodable (envoi / téléchargement / export
    interrompu, index complet en tête de fichier) est lui aussi refusé (``truncated_extent``)."""
    return _undecodable(path) or truncated_extent(path) is not None


def _undecodable(path: Path) -> bool:
    path = Path(path)
    if video_decodes(path):
        return False
    try:
        from services.video_convert import needs_conversion, probe_streams
        return not (needs_conversion(path) and (probe_streams(path) or {}).get("video"))
    except Exception:  # pas de ffprobe : on s'en tient au décodage OpenCV
        return True


def refusal_reason(path: Path) -> str:
    """Motif affiché pour un fichier refusé par ``refused_at_import``."""
    extent = None if _undecodable(path) else truncated_extent(path)
    if extent is None:
        return "aucune image décodable"
    readable, announced = extent
    return (f"fichier incomplet : seul le début est lisible, environ {_clock(readable)} sur {_clock(announced)} "
            "annoncées — envoi, téléchargement ou export interrompu ?")


def _clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes, sec = divmod(seconds, 60)
    return f"{minutes} min {sec:02d} s" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"


MIN_DURATION_CHECKED = 5.0   # en dessous : pas de contrôle de la fin (extraits très courts)
END_PROBE_RATIO = 0.9        # instant contrôlé : 90 % de la durée annoncée de la piste vidéo
SEARCH_STEPS = 6             # recherche de la partie lisible : précision ≈ durée / 64


def _video_duration(path: Path) -> float:
    """Durée annoncée de la PISTE VIDÉO (pas du conteneur : une piste audio plus longue fausserait le contrôle)."""
    import json
    import subprocess
    from services.video_convert import _tool
    out = subprocess.run([_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=duration:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        return 0.0
    data = json.loads(out.stdout or "{}")
    for value in [*(s.get("duration") for s in data.get("streams") or []), (data.get("format") or {}).get("duration")]:
        try:
            if value not in (None, "N/A") and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _frame_at(path: Path, seconds: float) -> bool | None:
    """True / False : ffmpeg décode / ne décode aucune image à partir de cet instant ; None : contrôle impossible."""
    import subprocess
    from services.video_convert import _tool
    try:
        out = subprocess.run([_tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{seconds:.3f}", "-i", str(path),
                              "-map", "0:v:0", "-frames:v", "1", "-f", "framemd5", "-"],
                             capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return any(line and not line.startswith("#") for line in out.stdout.splitlines())


def truncated_extent(path: Path) -> tuple[float, float] | None:
    """P2-1256 : ``(secondes lisibles, durée annoncée)`` si la fin de la vidéo n'est pas décodable, sinon None.

    Un MP4 dont l'index est en tête (« faststart ») mais dont l'envoi s'est arrêté à mi-chemin s'ouvre et ses
    premières images se lisent : le contrôle des 12 premières images l'acceptait, l'analyse ne couvrait alors qu'une
    partie du match en le présentant comme entier. Refus seulement sur constat certain : ffmpeg lit une image au
    début ET aucune à 90 % de la durée annoncée. Tout doute (pas de ffmpeg, durée inconnue, erreur, délai) → None."""
    try:
        announced = _video_duration(Path(path))
    except Exception:
        return None
    if announced < MIN_DURATION_CHECKED:
        return None
    probe = announced * END_PROBE_RATIO
    if _frame_at(path, probe) is not False or _frame_at(path, 0.0) is not True:
        return None
    lo, hi = 0.0, probe
    for _ in range(SEARCH_STEPS):
        mid = (lo + hi) / 2
        found = _frame_at(path, mid)
        if found is None:
            break
        lo, hi = (mid, hi) if found else (lo, mid)
    return lo, announced
