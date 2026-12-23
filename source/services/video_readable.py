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
    vidéo connue de ffprobe, aucune image lue) est refusé."""
    path = Path(path)
    if video_decodes(path):
        return False
    try:
        from services.video_convert import needs_conversion, probe_streams
        return not (needs_conversion(path) and (probe_streams(path) or {}).get("video"))
    except Exception:  # pas de ffprobe : on s'en tient au décodage OpenCV
        return True
