"""P2-548 : zone du bandeau recadrée sur l'incrustation fixe.

Un bandeau en haut à gauche ENTOURÉ d'un public texturé qui défile (caméra qui panoramique) : la zone candidate
(0–42 % × 0–20 %) contenait surtout du public, Tesseract en tirait du texte poubelle et de faux scores (7–2, 7–4,
2–34, 0–9…, 9 lectures fausses sur 12 images). La zone est maintenant recadrée sur le rectangle englobant des contours
présents sur ≥ 80 % des images (plus une marge pour les secondes du chrono)."""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr
from services.vision_baseline import _refine_overlay_rect, _scoreboard_candidates

_RNG = np.random.default_rng(7)
_CROWD = cv2.GaussianBlur(_RNG.integers(0, 255, (150, 4000, 3)).astype(np.uint8), (5, 5), 0)
_BOX = (10, 10, 330, 110)  # x1, y1, x2, y2 de l'incrustation (pixels, image 1280×720)


def _frame(i: int, crowd: bool = True) -> np.ndarray:
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = (170, 120, 40)
    if crowd:
        off = (i * 137) % 2700  # le public défile
        img[:150] = _CROWD[:, off:off + 1280]
    x1, y1, x2, y2 = _BOX
    cv2.rectangle(img, (x1, y1), (x2, y2), (30, 30, 30), -1)
    cv2.putText(img, "CNM 2", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
    cv2.putText(img, "GWP 1", (20, 95), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
    cv2.putText(img, f"Q1 5:{40 - i % 30:02d}", (170, 75), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
    return img


def _px(rect, w=1280, h=720):
    x, y, rw, rh = rect
    return x * w, y * h, (x + rw) * w, (y + rh) * h


def test_zone_is_cropped_on_the_overlay_inside_moving_crowd():
    frames = [_frame(i) for i in range(12)]
    best = _scoreboard_candidates(frames)[0]
    assert best.name == "top_left"
    x1, y1, x2, y2 = _px((best.x, best.y, best.w, best.h))
    # Le texte de l'incrustation reste entièrement dans le cadre (chrono compris)…
    assert x1 <= 20 and y1 <= 25 and x2 >= 300 and y2 >= 100, (x1, y1, x2, y2)
    # … et le cadre a nettement rétréci (zone d'origine : 537 × 144 px).
    assert (x2 - x1) * (y2 - y1) < 0.6 * 537 * 144


def test_two_zones_cropped_on_the_same_overlay_are_read_once():
    frames = [_frame(i) for i in range(12)]
    rects = [(c.x, c.y, c.w, c.h) for c in _scoreboard_candidates(frames)]
    assert len(rects) == len(set(rects)) == 3


def test_still_textured_zone_is_unchanged():
    """Caméra fixe, décor texturé immobile : tout est « fixe », le recadrage couvrirait ≥ 70 % → zone inchangée."""
    frame = _frame(0)
    frame[:150] = _CROWD[:, :1280]
    frames = [frame.copy() for _ in range(6)]
    rect = (0.0, 0.0, 0.42, 0.2)
    assert _refine_overlay_rect(frames, rect) == rect


def test_fewer_than_three_frames_or_nothing_fixed_is_unchanged():
    rect = (0.0, 0.0, 0.42, 0.2)
    assert _refine_overlay_rect([_frame(0), _frame(1)], rect) == rect
    # Aucune incrustation, seulement du public qui défile : rien de fixe → zone inchangée.
    frames = []
    for i in range(8):
        img = np.zeros((720, 1280, 3), np.uint8)
        off = (i * 137) % 2700
        img[:150] = _CROWD[:, off:off + 1280]
        frames.append(img)
    assert _refine_overlay_rect(frames, rect) == rect


class _Cap:
    def __init__(self, frame):
        self.frame = frame

    def set(self, *_):
        return True

    def read(self):
        return True, self.frame


def test_half_read_two_line_score_keeps_reading(monkeypatch):
    """« Ms 2 ar 5:38 » (chrono + un seul nombre) ne s'arrête plus là : la lecture en texte épars donne le score."""
    calls = []

    def fake(variant, config="--psm 7"):
        calls.append(config)
        if config == "--psm 11":
            return "CNM 2 GWP 1 Q1 5:38", 0.9
        return "Ms 2 ar 5:38", 0.5

    monkeypatch.setattr(ocr, "_ocr_once", fake)
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    text, _conf = ocr.ocr_image(np.zeros((60, 200, 3), np.uint8))
    parsed = ocr.parse_scoreboard_text(text)
    assert (parsed["home_score"], parsed["away_score"]) == (2, 1)
    assert "--psm 11" in calls


def test_clock_only_zone_still_stops_after_one_reading(monkeypatch):
    """Zone du chrono seule (bandeau scindé) : une seule lecture, comme avant (pas de coût ajouté)."""
    calls = []

    def fake(variant, config="--psm 7"):
        calls.append(config)
        return "Q1 5:38", 0.9

    monkeypatch.setattr(ocr, "_ocr_once", fake)
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    ocr.ocr_image(np.zeros((60, 200, 3), np.uint8))
    assert calls == ["--psm 7"]


def test_sparse_reading_with_three_numbers_is_never_kept(monkeypatch):
    """Texte épars qui dédouble un chiffre (« CNM 2 5 GWP 1 ») : jamais retenu (lu 2–5 à 87 % sinon)."""

    def fake(variant, config="--psm 7"):
        if config == "--psm 11":
            return "CNM 2 5 GWP 1 Q1 5:36", 0.87
        return "Ms 2 ar 5:36", 0.53

    monkeypatch.setattr(ocr, "_ocr_once", fake)
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    text, _conf = ocr.ocr_image(np.zeros((60, 200, 3), np.uint8))
    assert ocr.parse_scoreboard_text(text)["home_score"] is None


@pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")
def test_real_reading_no_longer_invents_scores_from_the_crowd(monkeypatch):
    """Lecture RÉELLE (Tesseract) sur 12 images : avant, 9 scores faux (7–2, 7–4, 2–34, 0–9…) ; vrai score 2–1."""
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    frames = [_frame(i) for i in range(12)]
    cands = [
        {"name": c.name, "x": c.x, "y": c.y, "w": c.w, "h": c.h, "score": c.score}
        for c in _scoreboard_candidates(frames)
    ]
    scores = []
    for frame in frames:
        obs = ocr.read_frame_observation(_Cap(frame), 10.0, cands)
        if obs is not None and obs.home_score is not None:
            scores.append((obs.home_score, obs.away_score))
    # Après recadrage + lecture « texte épars » (psm 11) : 11 justes sur 12 en local (marge pour d'autres versions).
    assert scores.count((2, 1)) >= 6, scores
    wrong = [s for s in scores if s != (2, 1)]
    assert len(wrong) <= 3, scores
    # Aucun nombre inventé au-delà du vrai score (avant : 7, 34, 4, 9 lus dans le public).
    assert all(max(s) <= 2 for s in scores), scores
