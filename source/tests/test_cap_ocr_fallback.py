"""Sans le programme Tesseract, les numéros de bonnet sont lus par RapidOCR (module Python installé avec
AquaMetric) : le PC d'une utilisatrice sans Tesseract lit quand même les numéros."""
import cv2
import numpy as np
import pytest

from tracking3d import ocr


def _cap_frame(number: str, r=22):
    frame = np.full((200, 200, 3), (150, 110, 40), np.uint8)          # eau
    cv2.circle(frame, (100, 100), r, (245, 245, 245), -1)              # bonnet blanc
    size = cv2.getTextSize(number, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)[0]
    cv2.putText(frame, number, (100 - size[0] // 2, 100 + size[1] // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                (20, 20, 20), 2, cv2.LINE_AA)
    return frame


@pytest.mark.parametrize("num", ["3", "7", "11"])
def test_rapidocr_reads_cap_when_tesseract_missing(monkeypatch, num):
    import rapidocr_onnxruntime  # noqa: F401 - installé avec AquaMetric et en CI : ne pas sauter le test
    monkeypatch.setattr(ocr, "_HAS_TESS", False)
    monkeypatch.setattr(ocr, "_STATUS", None)
    ok, msg = ocr.ocr_status()
    assert ok and "RapidOCR" in msg
    got = ocr.read_number(_cap_frame(num), 100, 100, 22, "A")
    assert got is not None and got[0] == int(num), got
