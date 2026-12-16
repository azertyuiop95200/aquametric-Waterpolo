"""P1-532 : Tesseract (logiciel local, ou serveur sans RapidOCR) lisait le tableau en « --psm 7 » (une seule ligne) :
un tableau sur deux lignes — noms + score en haut, période + chrono en bas — n'était jamais lu (« 0 lecture du score »
sur une vidéo au tableau parfaitement net). Sans chrono lu en une ligne, la zone est relue en bloc (« --psm 6 »)."""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr


def _two_line_board(home: int, away: int, clock: str) -> np.ndarray:
    img = np.full((108, 500, 3), (178, 111, 31), dtype=np.uint8)  # eau bleue autour
    cv2.rectangle(img, (40, 8), (460, 100), (0, 0, 0), -1)
    cv2.putText(img, f"GRANVILLE {home} - {away} CNM", (58, 48), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
    cv2.putText(img, f"P1  {clock}", (175, 88), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (0, 255, 255), 2)
    return img


@pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")
def test_two_line_scoreboard_is_read_by_tesseract(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    text, conf = ocr.ocr_image(_two_line_board(1, 0, "7:15"))
    parsed = ocr.parse_scoreboard_text(text)
    assert parsed["clock_seconds"] == 435, text
    assert (parsed["home_score"], parsed["away_score"]) == (1, 0), text
    assert conf > 0.4


def test_block_reading_only_when_single_line_has_no_clock(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    calls = []

    def fake(img, config="--psm 7"):
        calls.append(config)
        return ("GRANVILLE 2 - 1 CNM P2 5:05", 0.8) if config == "--psm 6" else ("GRANVILLE 2 - 1 CNM", 0.7)
    monkeypatch.setattr(ocr, "_ocr_once", fake)
    text, _ = ocr.ocr_image(np.zeros((60, 200, 3), dtype=np.uint8))
    assert ocr.parse_scoreboard_text(text)["clock_seconds"] == 305
    assert calls.count("--psm 6") >= 1

    calls.clear()
    monkeypatch.setattr(ocr, "_ocr_once", lambda img, config="--psm 7": (calls.append(config) or ("Q1 7:30 2 1", 0.9)))
    assert ocr.ocr_image(np.zeros((60, 200, 3), dtype=np.uint8)) == ("Q1 7:30 2 1", 0.9)
    assert calls == ["--psm 7"]  # première lecture utile : aucun appel en plus
