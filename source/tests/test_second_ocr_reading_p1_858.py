"""P1-858 : logiciel local avec Tesseract installé : score non lu alors que le chrono l'est, relu par RapidOCR."""
import cv2
import numpy as np
import pytest

from services import scoreboard_ocr as ocr


def _setup(monkeypatch, first, second, backend="auto"):
    calls = []
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", backend)
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setattr(ocr, "_ocr_once", lambda _i, _c: (first, .7))
    monkeypatch.setattr(ocr, "_onnx_engine", lambda: object())
    monkeypatch.setattr(ocr, "_onnx_image", lambda _i: (calls.append(1), (second, .95))[1])
    return calls


IMAGE = np.zeros((40, 340, 3), np.uint8)


def test_missing_score_is_read_again(monkeypatch):
    _setup(monkeypatch, "ROUEN @-Q@NICE Q1 7:58", "ROUEN0-0NICEQ17:58")
    assert ocr.ocr_image(IMAGE) == ("ROUEN0-0NICEQ17:58", .95)


@pytest.mark.parametrize("second", ["ROUEN0-0NICEQ16:58", "ROUEN0-0NICEQ27:58", "ROUEN NICE Q1 7:58", ""])
def test_contradicting_or_useless_second_reading_is_ignored(monkeypatch, second):
    _setup(monkeypatch, "ROUEN @-Q@NICE Q1 7:58", second)
    assert ocr.ocr_image(IMAGE)[0] == "ROUEN @-Q@NICE Q1 7:58"


@pytest.mark.parametrize("first,backend", [("Q1 7:58 2 1", "auto"), ("SPONSOR", "auto"), ("ROUEN @-Q@NICE Q1 7:58", "tesseract")])
def test_second_engine_is_not_called_for_nothing(monkeypatch, first, backend):
    calls = _setup(monkeypatch, first, "Q1 7:58 5 5", backend)
    assert ocr.ocr_image(IMAGE)[0] == first and not calls


def test_real_small_digits(monkeypatch):
    """Image réelle d'une partie de capture en 4 vues (640 de large)."""
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    if not ocr.tesseract_available() or ocr._onnx_engine() is None:
        pytest.skip("les deux moteurs sont nécessaires")
    image = np.full((38, 340, 3), 20, np.uint8)
    cv2.putText(image, "ROUEN 0 - 0 NICE   Q1 7:58", (11, 25), cv2.FONT_HERSHEY_SIMPLEX, .575, (255, 255, 255), 1, cv2.LINE_AA)
    parsed = ocr.parse_scoreboard_text(ocr.ocr_image(image)[0])
    assert (parsed["home_score"], parsed["away_score"], parsed["period"], parsed["clock_seconds"]) == (0, 0, 1, 478)


@pytest.mark.parametrize("text,score", [
    ("4 ROUEN 1-Q@NICE Q1 6:22", None), ("7 ROUEN 1-QNICE Q1 4:24", None), ("6 ROUEN1-@NICE Q1 3:10", None),
    ("ROUEN 1-0 NICE Q1 6:22", (1, 0)), ("ROUEN 4 NICE 1 Q1 6:22", (4, 1)), ("ROUEN 4 - NICE 1 Q1 6:22", (4, 1)),
    ("GWP 1 - QATAR 2 Q1 5:00", (1, 2)), ("ROUEN 3 - 2 NICE - QT 2 5:00", (3, 2))])
def test_unread_zero_never_becomes_another_score(text, score):
    """Un parasite avant le nom devenait le score : 4–1, 7–1, 4–1… et plus aucun but n'était repéré."""
    with ocr.known_team_names("Rouen", "Nice"):
        parsed = ocr.parse_scoreboard_text(text)
    assert (parsed["home_score"], parsed["away_score"]) == (score or (None, None))
    assert parsed["clock_seconds"]
