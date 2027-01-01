"""P2-2631 (sonde 703 `sonde_un_fichier_pause.py --pause-board blank …`) : plan figé dont l'image change d'un coup (bandeau
retiré pendant la pause) — la page résultat disait « Aucun mouvement mesurable dans la vidéo (image figée ou quasi figée) :
aucune fenêtre de jeu ni aucun moment d'action n'est proposé », et listait pourtant deux « Action non classée candidate —
Forte activité visuelle détectée » (sauts d'image). Plan figé : aucun moment proposé, comme les fenêtres (P1-531)."""
import os
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.autonomous_engine import infer_candidates
from services.vision_baseline import scan_local_video


def _write(path: Path, seconds: int = 60, fps: int = 10) -> None:
    w, h = 640, 360
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened()
    for i in range(seconds * fps):
        frame = np.full((h, w, 3), (190, 135, 35), dtype=np.uint8)
        if i < seconds * fps // 2:  # bandeau présent, puis retiré d'un coup (pause)
            cv2.rectangle(frame, (40, 20), (200, 60), (20, 20, 20), -1)
        writer.write(frame)
    writer.release()


def test_still_video_with_one_jump_proposes_no_moment(tmp_path):
    video = tmp_path / "still_jump.mp4"
    _write(video)
    result = scan_local_video(video, tmp_path / "ev", target_samples=30)
    assert result.video_type == "still_video_candidate"
    assert result.interesting_moments == []
    from services.vision_baseline import _interesting_moments
    assert _interesting_moments(result.samples)  # le saut d'image passe bien le seuil de mouvement (cas de la sonde)
    assert any("ni aucun moment d'action" in lim for lim in result.limitations)
    assert not [c for c in infer_candidates([], result.interesting_moments)
                if c.event_type == "unclassified_action_candidate"]

