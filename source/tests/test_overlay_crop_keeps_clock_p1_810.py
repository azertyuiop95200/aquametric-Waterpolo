"""P1-810 : bandeau en ligne « ROUEN 1 - 0 NICE  Q2 7:50 » : le recadrage sur les contours FIXES (P2-548) s'arrêtait
après le dernier texte fixe + 3 % de marge ; le chrono, dont les chiffres changent à chaque image, tombait hors du cadre :
aucun chrono lu de toute la vidéo, période lue sur un bout coupé (« Q2 7 » → « Q3% » : période 3 inventée)."""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr
from services.vision_baseline import _scoreboard_candidates

_RNG = np.random.default_rng(5)
_WATER = [_RNG.integers(-12, 13, (540, 960, 1)).astype(np.int16) for _ in range(4)]
_CROWD = cv2.GaussianBlur(_RNG.integers(0, 255, (110, 4000, 3)).astype(np.uint8), (5, 5), 0)
_FONT = cv2.FONT_HERSHEY_SIMPLEX


def _frame(i, clock_first=False, plate=True, crowd=False, y0=0):
    img = np.zeros((540, 960, 3), np.int16)
    img[:] = (170, 120, 40)
    img = np.clip(img + _WATER[i % 4], 0, 255).astype(np.uint8)
    if crowd:
        off = (i * 137) % 2900
        img[:110] = _CROWD[:, off:off + 960]
    if plate:
        cv2.rectangle(img, (20, y0 + 20), (560, y0 + 70), (20, 20, 20), -1)
    clock, teams = f"Q{1 + i // 10} {7 - i % 7}:{(50 - 7 * i) % 60:02d}", f"ROUEN {i // 6} - {i // 9} NICE"
    text = f"{clock}  {teams}" if clock_first else f"{teams}  {clock}"
    cv2.putText(img, text, (32, y0 + 56), _FONT, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
    end = 32 + cv2.getTextSize(text, _FONT, 1.0, 2)[0][0]
    return img, end


@pytest.mark.parametrize("kind", [{}, {"clock_first": True}, {"plate": False}, {"y0": 450}, {"crowd": True}])
def test_crop_contains_the_whole_line_clock_included(kind):
    frames, ends = zip(*[_frame(i, **kind) for i in range(20)])
    best = _scoreboard_candidates(list(frames))[0]
    x1, x2 = best.x * 960, (best.x + best.w) * 960
    assert x1 <= 36 and x2 >= max(ends), (kind, best, max(ends))
    if kind.get("crowd"):
        assert x2 <= 580  # le public qui défile à droite de l'incrustation n'est pas rapporté


@pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")
def test_clock_period_and_score_read_inside_the_crop(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    frames = [_frame(i)[0] for i in range(20)]
    best = _scoreboard_candidates(frames)[0]
    for i in (1, 8, 13, 19):
        parsed = ocr.parse_scoreboard_text(ocr.ocr_image(ocr._roi(frames[i], (best.x, best.y, best.w, best.h)))[0])
        assert (parsed["period"], parsed["clock_seconds"], parsed["home_score"], parsed["away_score"]) == (
            1 + i // 10, (7 - i % 7) * 60 + (50 - 7 * i) % 60, i // 6, i // 9)


def test_clock_beside_a_two_line_score_inside_a_moving_crowd():
    """P1-812 : score sur deux lignes à gauche, chrono centré à droite, plaque entourée d'un public qui défile : la
    hauteur du cadre est celle de la plaque, le fond calme est À L'INTÉRIEUR de la plaque et non autour."""
    frames = []
    for i in range(20):
        img = _frame(i, plate=False, crowd=True)[0]
        img[:110] = _CROWD[:, (i * 137) % 2900:(i * 137) % 2900 + 960]
        cv2.rectangle(img, (20, 12), (300, 96), (20, 20, 20), -1)
        cv2.putText(img, f"ROU {i // 6}", (30, 46), _FONT, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.putText(img, f"NIC {i // 9}", (30, 86), _FONT, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.putText(img, f"Q{1 + i // 10} {7 - i % 7}:{(50 - 7 * i) % 60:02d}", (165, 64), _FONT, .9, (0, 220, 255), 2, cv2.LINE_AA)
        frames.append(img)
    best = _scoreboard_candidates(frames)[0]
    assert best.x * 960 <= 32 and 284 <= (best.x + best.w) * 960 <= 330, best
