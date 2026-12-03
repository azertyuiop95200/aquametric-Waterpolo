"""Ouverture des vidéos : décodage matériel (carte graphique) quand il est disponible.

Sur un PC portable, décoder une vidéo 1080p à 60 i/s occupe souvent plus le processeur que toute l'analyse ;
la carte graphique (D3D11 / DXVA sous Windows, VAAPI sous Linux) le fait presque gratuitement. Repli
automatique sur le décodage logiciel si elle n'est pas utilisable (AQUAMETRIC_HW_DECODE=0 pour l'interdire).
"""
from __future__ import annotations

import os

import cv2

_HW_BROKEN: set[str] = set()


def open_video(path, hw: bool = True):
    path = str(path)
    if hw and os.getenv("AQUAMETRIC_HW_DECODE", "1") != "0" and path not in _HW_BROKEN \
            and hasattr(cv2, "CAP_PROP_HW_ACCELERATION"):
        try:
            cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG,
                                   [cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_ANY])
            if cap.isOpened():
                ok, fr = cap.read()
                if ok and fr is not None and fr.ndim == 3 and fr.shape[2] == 3:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    return cap
            cap.release()
        except Exception:  # noqa: BLE001
            pass
        _HW_BROKEN.add(path)
    return cv2.VideoCapture(path)


def hw_status(path) -> str:
    cap = open_video(path)
    try:
        acc = int(cap.get(cv2.CAP_PROP_HW_ACCELERATION)) if hasattr(cv2, "CAP_PROP_HW_ACCELERATION") else 0
    finally:
        cap.release()
    return "matériel" if acc not in (0, -1) else "logiciel"
