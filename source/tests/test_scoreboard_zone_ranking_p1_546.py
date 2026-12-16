"""P1-546 : choix des zones du bandeau et lecture d'un score sur deux lignes.

(a) Une tribune / un public très texturé en haut de l'image (qui défile quand la caméra panoramique) saturait le score
    des trois zones du haut : un bandeau en BAS n'était jamais lu (0 lecture). Les zones sont maintenant classées sur
    les seuls contours fixes (présents sur au moins la moitié des images) et le contraste de l'image médiane.
(b) « C 2 » (une ligne d'un score sur deux lignes, 86 %) l'emportait sur la lecture en bloc « CNM 2 > GWP 1 » (55 %) :
    une lecture sans chrono, sans période et avec moins de deux nombres ne vaut plus que la moitié de sa confiance."""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr
from services.vision_baseline import (
    _SCOREBOARD_REGIONS,
    _persistent_region_score,
    _region_score,
    _scoreboard_candidates,
)

_RNG = np.random.default_rng(7)
_CROWD = cv2.GaussianBlur(_RNG.integers(0, 255, (150, 4000, 3)).astype(np.uint8), (5, 5), 0)


def _frame(i: int, layout: str, home: int = 2, away: int = 1, crowd: bool = True) -> np.ndarray:
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = (170, 120, 40)
    if crowd:
        off = (i * 137) % 2700  # la caméra panoramique : le public défile
        img[:150] = _CROWD[:, off:off + 1280]
    clock = f"5:{40 - i % 30:02d}"
    if layout == "bottom_split":
        cv2.rectangle(img, (10, 610), (240, 705), (30, 30, 30), -1)
        cv2.putText(img, f"CNM {home}", (20, 650), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
        cv2.putText(img, f"GWP {away}", (20, 695), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
        cv2.rectangle(img, (1000, 630), (1270, 700), (30, 30, 30), -1)
        cv2.putText(img, f"Q1 {clock}", (1010, 680), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (0, 255, 255), 2)
    elif layout == "bottom_center":
        cv2.rectangle(img, (400, 630), (880, 700), (30, 30, 30), -1)
        cv2.putText(img, f"CNM {home} - {away} GWP  Q2 {clock}", (410, 680), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                    (255, 255, 255), 2)
    return img


def _names(frames):
    return [c.name for c in _scoreboard_candidates(frames)]


@pytest.mark.parametrize("layout, expected", [("bottom_split", "bottom"), ("bottom_center", "bottom")])
def test_bottom_overlay_wins_over_moving_textured_stands(layout, expected):
    frames = [_frame(i, layout) for i in range(12)]
    names = _names(frames)
    assert names[0].startswith(expected), names
    if layout == "bottom_split":
        assert {"bottom_left", "bottom_right"} <= set(names), names


def test_still_camera_score_is_unchanged():
    """Caméra fixe, décor immobile : contours identiques sur toutes les images → même score qu'avant."""
    frame = _frame(0, "bottom_split", crowd=False)
    frames = [frame.copy() for _ in range(6)]
    for rect in _SCOREBOARD_REGIONS.values():
        assert _persistent_region_score(frames, rect) == pytest.approx(_region_score(frame, rect), abs=1e-6)


def test_fewer_than_three_frames_keeps_the_mean_score():
    frames = [_frame(i, "bottom_split") for i in range(2)]
    cands = _scoreboard_candidates(frames)
    by_name = {c.name: c.score for c in cands}
    for name, score in by_name.items():
        expected = np.mean([_region_score(f, _SCOREBOARD_REGIONS[name]) for f in frames])
        assert score == pytest.approx(round(float(expected), 3), abs=1e-3)


def test_one_number_without_clock_never_beats_a_two_number_reading():
    assert ocr._ocr_utility("C 2", 0.86) < ocr._ocr_utility("CNM 2 > GWP 1 so —", 0.55)
    # Inchangé quand la lecture contient chrono / période / deux nombres.
    assert ocr._ocr_utility("Q1 5:40", 0.9) == pytest.approx(0.9 + 0.18 + 0.12)
    assert ocr._ocr_utility("CNM 2 1 GWP", 0.7) == pytest.approx(0.78)


class _Cap:
    def __init__(self, frame):
        self.frame = frame

    def set(self, *_):
        return True

    def read(self):
        return True, self.frame


@pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")
@pytest.mark.parametrize("layout, period", [("bottom_split", 1), ("bottom_center", 2)])
def test_real_bottom_scoreboard_is_read_with_textured_stands(layout, period, monkeypatch):
    """Lecture RÉELLE (Tesseract) : avant, aucune zone du bas n'était candidate → aucune lecture."""
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    frames = [_frame(i, layout) for i in range(12)]
    cands = [
        {"name": c.name, "x": c.x, "y": c.y, "w": c.w, "h": c.h, "score": c.score}
        for c in _scoreboard_candidates(frames)
    ]
    obs = ocr.read_frame_observation(_Cap(frames[0]), 10.0, cands)
    assert obs is not None
    assert (obs.home_score, obs.away_score, obs.period) == (2, 1, period), obs
    assert obs.clock_seconds == 340


@pytest.mark.parametrize(
    "text, period, clock",
    [
        ("Q15:40", 1, 340),
        ("CNM 2 GWP 1 Q15:40", 1, 340),
        ("P27:12", 2, 432),
        ("Q10:45", 1, 45),
        ("2 1 Q35:00", 3, 300),
        # Inchangés
        ("Q2 5:40", 2, 340),
        ("Q3 15:00", 3, 900),
        ("CNM 2 1 GWP Q1 6:00", 1, 360),
    ],
)
def test_period_glued_to_clock_p1_547(text, period, clock):
    """P1-547 : « Q15:40 » (OpenCV/Tesseract d'une autre version) était lu chrono 15:40, période inconnue."""
    parsed = ocr.parse_scoreboard_text(text)
    assert (parsed["period"], parsed["clock_seconds"]) == (period, clock)


def test_glued_period_keeps_the_score_p1_547():
    parsed = ocr.parse_scoreboard_text("CNM 2 GWP 1 Q15:40")
    assert (parsed["home_score"], parsed["away_score"]) == (2, 1)
