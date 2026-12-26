"""P1-1454 : bandeau CENTRÉ « GRANVILLE 1 - 0 LILLE   Q1  7:20 » de ≈ 62 % de la largeur de l'image (sonde du passage
541, vidéo unique Q1 → Q2) : plus large que la zone « haut centre » (24–76 %) et que la zone « haut large » (0–72 %), il
était lu coupé des deux côtés (« ANVILLE1-OLILLE Q1 7: ») : secondes du chrono jamais lues, confiance du score 61–77 %.
La zone coupée est élargie à toute la largeur quand le bandeau n'y est plus coupé."""
import cv2
import numpy as np

from services.vision_baseline import _scoreboard_candidates


def _frame(i: int) -> np.ndarray:
    img = np.full((720, 1280, 3), (168, 111, 30), np.uint8)
    rng = np.random.default_rng(i)
    img[200:] = np.clip(img[200:].astype(int) + rng.integers(-12, 12, img[200:].shape), 0, 255).astype(np.uint8)
    text = f"GRANVILLE {1 if i > 4 else 0} - 0 LILLE   Q1  7:{59 - i:02d}"
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 1.55, 3)
    x = (1280 - tw) // 2
    cv2.rectangle(img, (x - 14, 18), (x + tw + 14, 36 + th), (0, 0, 0), -1)
    cv2.putText(img, text, (x, 28 + th), cv2.FONT_HERSHEY_SIMPLEX, 1.55, (255, 255, 255), 3, cv2.LINE_AA)
    return img


def test_wide_centered_band_is_read_whole():
    frames = [_frame(i) for i in range(12)]
    best = _scoreboard_candidates(frames)[0]
    band_left = (1280 - cv2.getTextSize("GRANVILLE 0 - 0 LILLE   Q1  7:59", cv2.FONT_HERSHEY_SIMPLEX, 1.55, 3)[0][0]) / 2
    assert band_left / 1280 < 0.24  # le bandeau déborde bien de la zone « haut centre »
    assert best.x <= (band_left - 14) / 1280 + 0.005, best
    assert best.x + best.w >= 1 - (band_left - 14) / 1280 - 0.005, best
