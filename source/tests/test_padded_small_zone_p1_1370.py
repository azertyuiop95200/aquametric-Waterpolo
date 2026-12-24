"""P1-1370 : zone détectée automatiquement au ras d'un bandeau à petites lettres (« GRA 3 - 1 LIL  Q2 5:22 », 11 px,
360p, CRF 44 : zone de 22 px de haut dont les bords tombent sur le texte) : le moteur ne lisait que « GRA2 LIL Q25:38 »
ou « Q25:28 », aucun score sur 8 images. Une zone de moins de 32 px lue sans score est relue avec une marge."""
from pathlib import Path

import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as so

DATA = Path(__file__).parent / "data_rapid_banner"
TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])
TIGHT = {"name": "candidate_0", "x": 0.027, "y": 0.017, "w": 0.23, "h": 0.061}  # zone réelle du banc (640×360)


def _frame(crop=None):
    frame = np.full((360, 640, 3), (150, 95, 25), np.uint8)
    if crop is not None:
        frame[:crop.shape[0], :crop.shape[1]] = crop
    return frame


def test_small_zone_without_score_is_read_again_with_a_margin(monkeypatch):
    sizes = []

    def fake_ocr(img):
        sizes.append(img.shape[:2])
        return ("GRA3-1LIL Q2 5:22", 0.9) if img.shape[0] > 23 else ("Q25:22", 0.85)

    monkeypatch.setattr(so, "ocr_image", fake_ocr)
    obs = so._padded_small_zone(12.0, _frame(), [TIGHT])
    assert obs is not None and (obs.home_score, obs.away_score) == (3, 1)
    assert sizes and sizes[0][0] > 22  # relue plus grande que la zone d'origine (22 px)


def test_margin_read_without_score_gives_nothing(monkeypatch):
    monkeypatch.setattr(so, "ocr_image", lambda img: ("Q25:22", 0.85))
    assert so._padded_small_zone(12.0, _frame(), [TIGHT]) is None


def test_large_zone_is_never_read_again(monkeypatch):
    calls = []
    monkeypatch.setattr(so, "ocr_image", lambda img: calls.append(1) or ("GRA 3-1 LIL", 0.9))
    big = dict(TIGHT, h=0.2)  # 72 px
    assert so._padded_small_zone(12.0, _frame(), [big]) is None
    assert calls == []


def _real_engine():
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except Exception:
        pytest.skip("RapidOCR absent (installé par scripts/install_dependencies.py en CI et sur le site)")
    if so._onnx_engine() is None:
        pytest.skip("RapidOCR indisponible")


@pytest.mark.parametrize("name, pair", [
    ("inline11px_crf44_tight_zone_522_3_1.png", (3, 1)),
    ("inline11px_crf44_tight_zone_444_3_2.png", (3, 2)),
])
def test_real_tight_zone_is_read_with_a_margin(monkeypatch, name, pair):
    _real_engine()
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    frame = _frame(cv2.imread(str(DATA / name)))
    with so.known_team_names(*TEAMS):
        obs = so._padded_small_zone(30.0, frame, [TIGHT])
    assert obs is not None and (obs.home_score, obs.away_score) == pair, obs and obs.raw_text
