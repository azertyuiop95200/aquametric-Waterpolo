"""P1-554 : bloc score sur deux lignes (« CNM h » / « GWP a ») avec le chrono à côté, dans la même incrustation.

Tesseract lisait le bloc d'une traite et mélangeait les lignes : « Sit gat 5:30 » (aucun score), « CNM Soy 5.15 we 2 C1 »
(FAUX 2–1 pour 3–2), chrono 5:25 lu 5:05. Sonde réelle (vidéo H.264 150 s, public qui défile, 4 buts ; moteur réel
``scan_local_video`` → OCR → relecture dense → ``infer_candidates``) : premier but jamais confirmé (lectures 1–7), chrono
3:58 au lieu de 5:58. Chaque ligne est maintenant relue seule quand la mise en page montre des lignes empilées."""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr

needs_tesseract = pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")

_RNG = np.random.default_rng(7)
_CROWD = cv2.GaussianBlur(_RNG.integers(0, 255, (150, 4000, 3)).astype(np.uint8), (5, 5), 0)
_RECT = (0.0, 0.0, 0.27, 0.16)


def _frame(i: int, home: int, away: int) -> np.ndarray:
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = (170, 120, 40)
    off = (i * 137) % 2700
    img[:150] = _CROWD[:, off:off + 1280]
    cv2.rectangle(img, (10, 10), (330, 110), (30, 30, 30), -1)
    cv2.putText(img, f"CNM {home}", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
    cv2.putText(img, f"GWP {away}", (20, 95), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
    cv2.putText(img, f"Q1 5:{40 - i:02d}", (170, 75), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
    return img


def _crop(i, home, away):
    return ocr._roi(_frame(i, home, away), _RECT)


@needs_tesseract
@pytest.mark.parametrize("i,home,away", [
    (10, 1, 0), (20, 1, 1), (5, 2, 1), (25, 3, 2), (10, 0, 1), (20, 4, 4), (0, 10, 9), (15, 10, 9),
])
def test_two_line_block_reads_score_and_clock(i, home, away):
    text, conf = ocr.ocr_image(_crop(i, home, away))
    parsed = ocr.parse_scoreboard_text(text)
    assert (parsed["home_score"], parsed["away_score"]) == (home, away), text
    assert parsed["clock_seconds"] == 5 * 60 + 40 - i, text
    assert parsed["period"] == 1, text
    assert 0.0 < conf <= 1.0


@needs_tesseract
def test_layout_finds_two_stacked_lines_and_the_clock_panel():
    layout = ocr._layout_lines(_crop(0, 2, 1))
    assert layout is not None
    lines, text_h, _gray = layout
    assert len(lines) == 3  # « CNM 2 », « GWP 1 », « Q1 5:40 »
    assert 10 <= text_h <= 40


def test_single_line_band_is_not_relaid_out():
    img = np.zeros((60, 700, 3), np.uint8)
    cv2.putText(img, "Q1 5:40  CNM 2 - 1 GWP", (10, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
    assert ocr._layout_lines(img) is None
    assert ocr._layout_line_read(img) is None


def test_empty_or_tiny_images_have_no_layout():
    assert ocr._layout_lines(np.zeros((0, 0, 3), np.uint8)) is None
    assert ocr._layout_lines(np.zeros((10, 20, 3), np.uint8)) is None
    assert ocr._layout_lines(np.zeros((80, 300, 3), np.uint8)) is None  # aucun caractère


@pytest.mark.parametrize("text,expected", [
    ("CNM 2 GWP 1 Q1 5:30", True),
    ("CNM 10 Q1 5:20 GWP 9", True),
    ("Q1 5:40 CNM 2 - 1 GWP", True),
    ("CNM Soy 5.15 we 2 C1", False),     # « C1 » douteux : le faux 2–1 n'est plus accepté d'office
    ("CNM 2 oy 5.05 we 1 C1", False),
    ("Sie $ at 5:20", False),            # chrono seul
    ("CNM 2 GWP 1", False),              # ni chrono ni période
    ("Q1 7:34 28 CNM 0-0 GWP", False),   # trois nombres : jamais pris pour une relecture propre
])
def test_clean_score_read(text, expected):
    assert ocr._clean_score_read(text) is expected


def test_clean_single_line_read_does_not_trigger_layout(monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setattr(ocr, "_ocr_once", lambda variant, config="--psm 7": ("Q1 5:40 CNM 2 - 1 GWP", 0.9))

    def boom(_img):
        raise AssertionError("relecture ligne par ligne inutile")

    monkeypatch.setattr(ocr, "_layout_line_read", boom)
    text, conf = ocr.ocr_image(np.full((60, 400, 3), 30, np.uint8))
    assert text == "Q1 5:40 CNM 2 - 1 GWP" and conf == 0.9


def test_layout_read_replaces_doubtful_score_only_when_clean(monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setattr(ocr, "_ocr_once", lambda variant, config="--psm 7": ("CNM Soy 5.15 we 2 C1", 0.41))
    monkeypatch.setattr(ocr, "_layout_line_read", lambda _img: ("CNM 3 GWP 2 Q1 5:15", 0.8))
    text, _ = ocr.ocr_image(np.full((60, 400, 3), 30, np.uint8))
    assert text == "CNM 3 GWP 2 Q1 5:15"
    # Relecture elle-même douteuse (trois nombres) : la lecture d'origine reste, rien n'est deviné.
    monkeypatch.setattr(ocr, "_layout_line_read", lambda _img: ("CNM 3 7 GWP 2 Q1 5:15", 0.8))
    text, _ = ocr.ocr_image(np.full((60, 400, 3), 30, np.uint8))
    assert text == "CNM Soy 5.15 we 2 C1"
