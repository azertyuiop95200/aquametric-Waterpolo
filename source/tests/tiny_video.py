"""Petites vidéos MP4 RÉELLES (décodables par OpenCV) pour les tests d'import / d'ajout de parties.

P2-1253 : l'ajout de parties refuse désormais tout de suite une partie illisible ; les tests qui envoyaient de faux
octets (« q3 ») envoient ces vidéos, différentes selon ``shade`` (sinon détectées comme doublons)."""
from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def tiny_mp4(shade: int = 0) -> bytes:
    import cv2
    import numpy as np
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tiny.mp4"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
        for i in range(6):
            writer.write(np.full((48, 64, 3), (shade * 37 + i * 9) % 255, dtype=np.uint8))
        writer.release()
        return path.read_bytes()
