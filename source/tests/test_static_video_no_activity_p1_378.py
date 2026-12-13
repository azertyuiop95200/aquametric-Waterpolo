"""P1-378 : une vidéo immobile (plan d'eau figé) ne produit aucun « moment de forte activité visuelle »."""
from pathlib import Path

import cv2
import numpy as np

from services.autonomous_engine import infer_candidates
from services.vision_baseline import FrameSignal, _interesting_moments, scan_local_video


def _write(path: Path, moving: bool, seconds: int = 10, fps: int = 10) -> None:
    w, h = 640, 360
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened()
    for i in range(seconds * fps):
        frame = np.full((h, w, 3), (190, 135, 35), dtype=np.uint8)
        if moving:
            x = 60 + (i * 7) % 500
            cv2.circle(frame, (x, 180), 18, (250, 250, 250), -1)
            cv2.circle(frame, (w - x, 230), 16, (20, 30, 220), -1)
        writer.write(frame)
    writer.release()


def test_static_water_video_has_no_activity_moment(tmp_path):
    video = tmp_path / "static.mp4"
    _write(video, moving=False)
    result = scan_local_video(video, tmp_path / "ev", target_samples=20)
    assert result.avg_pool_ratio > 0.35  # c'est bien de l'eau
    assert result.interesting_moments == []
    candidates = infer_candidates([], result.interesting_moments)
    assert not [c for c in candidates if c.event_type == "unclassified_action_candidate"]


def test_moving_video_still_has_activity_moment(tmp_path):
    video = tmp_path / "moving.mp4"
    _write(video, moving=True)
    result = scan_local_video(video, tmp_path / "ev", target_samples=20)
    assert result.interesting_moments


def test_moment_requires_motion_not_only_water():
    still = [FrameSignal(float(t), 0.9, 0.0, 0.0, 0.68, 0.23) for t in range(0, 40, 2)]
    assert _interesting_moments(still) == []
    moving = still + [FrameSignal(41.0, 0.9, 0.08, 0.0, 0.7, 0.3)]
    assert [m["second"] for m in _interesting_moments(moving)] == [41.0]
