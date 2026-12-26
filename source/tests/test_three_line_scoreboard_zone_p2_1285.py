"""P2-1285 : bandeau sur TROIS lignes (« GRA 3 » / « LIL 1 » / « Q2 5:22 ») plus haut que les zones de recherche (20 %
de l'image). La ligne du chrono était coupée par toutes les zones du haut : aucune zone ne contenait l'incrustation
entière, Tesseract ne lisait ni chrono ni période → 0 lecture du score (360p) ou du bruit (720p). La zone est agrandie
vers le centre de l'image (32 % au plus) quand l'incrustation y est entière."""
import cv2
import numpy as np
import pytest

from services.vision_baseline import _scoreboard_candidates, _taller_zone, _TALLER_ZONE_H

_RNG = np.random.default_rng(11)


def _water(i: int, h: int = 720, w: int = 1280) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    wave = np.sin(xx / 37.0 + i * 1.3) + np.sin(yy / 23.0 - i * 0.9)
    img = np.zeros((h, w, 3), np.float32)
    img[..., 0] = 160 + 20 * wave
    img[..., 1] = 110 + 15 * wave
    img[..., 2] = 20 + 8 * wave
    img += _RNG.normal(0, 8, (h, w, 1))
    return np.clip(img, 0, 255).astype(np.uint8)


def _three_lines(i: int, bottom: bool = False) -> np.ndarray:
    img = _water(i)
    y0 = 530 if bottom else 30
    cv2.rectangle(img, (40, y0), (240, y0 + 150), (25, 15, 15), -1)
    cv2.putText(img, "GRA  3", (50, y0 + 40), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (250, 250, 250), 2)
    cv2.putText(img, "LIL  1", (50, y0 + 86), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (250, 250, 250), 2)
    c = 322 - i
    cv2.putText(img, f"Q2 {c // 60}:{c % 60:02d}", (50, y0 + 132), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 210, 255), 2)
    return img


def _two_lines(i: int) -> np.ndarray:
    img = _water(i)
    cv2.rectangle(img, (40, 30), (370, 130), (25, 15, 15), -1)
    cv2.putText(img, "GRA 3 - 1 LIL", (50, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (250, 250, 250), 2)
    c = 322 - i
    cv2.putText(img, f"Q2  {c // 60}:{c % 60:02d}", (90, 116), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (250, 250, 250), 2)
    return img


def _contains(c, box_px, size=(1280, 720)):
    w, h = size
    x1, y1, x2, y2 = box_px
    return c.x * w <= x1 + 2 and c.y * h <= y1 + 2 and (c.x + c.w) * w >= x2 - 2 and (c.y + c.h) * h >= y2 - 2


def test_three_line_box_at_top_is_kept_whole():
    frames = [_three_lines(i) for i in range(12)]
    cands = _scoreboard_candidates(frames)
    assert any(_contains(c, (40, 30, 240, 180)) for c in cands), cands


def test_three_line_box_at_bottom_is_kept_whole():
    frames = [_three_lines(i, bottom=True) for i in range(12)]
    cands = _scoreboard_candidates(frames)
    assert any(_contains(c, (40, 530, 240, 680)) for c in cands), cands


def test_two_line_box_inside_the_zone_unchanged():
    frames = [_two_lines(i) for i in range(12)]
    cands = _scoreboard_candidates(frames)
    first = cands[0]
    assert first.y * 720 <= 32 and (first.y + first.h) * 720 >= 120
    # Zone recadrée d'avant : jamais agrandie au-delà des 20 % (l'incrustation n'était pas coupée).
    assert first.y + first.h <= 0.2 + 1e-6


@pytest.mark.parametrize("zone", [(0.24, 0.0, 0.52, 0.2), (0.0, 0.8, 0.42, 0.2)])
def test_taller_zone_none_without_overlay(zone):
    frames = [_water(i) for i in range(6)]
    assert _taller_zone(frames, zone) is None


def test_taller_zone_never_for_middle_zone():
    frames = [_three_lines(i) for i in range(6)]
    assert _taller_zone(frames, (0.0, 0.3, 0.4, 0.2)) is None
    assert _taller_zone(frames, (0.0, 0.0, 0.4, _TALLER_ZONE_H)) is None
