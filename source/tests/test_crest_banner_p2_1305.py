"""P2-1305 : bandeau en ligne « [écusson] 2 - 1 [rond] Q2 6:00 » (suite de P2-1300).
(a) Le liseré bleuté laissé par la compression autour des chiffres blancs formait une tache ÉPARSE dont l'enveloppe
convexe effaçait le haut du chrono (« 4:31 » relu « 4:21 », relecture écartée : le faux 3–20 restait).
(b) « CE - 1@ 02 6:00 7 » : écusson lu « CE », bruit après le chrono → faux 1–7 gardé (score différent interdit).
(c) Rond collé au score lu « 0 » (« 2-10 Q2 5:35 », score PROPRE) : jamais relu.
Jamais d'autre score inventé : unanimité d'au moins deux relectures, disposition du bandeau respectée."""
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr

DATA = Path(__file__).parent / "data_logo_banner"


def _crop(name):
    img = cv2.imread(str(DATA / name))
    assert img is not None
    return img


def test_sparse_fringe_never_erases_the_clock():
    img = _crop("row720_crest_89s.png")
    masked = ocr._logo_masked(img)
    assert masked is not None
    # chrono « 4:31 » (x ≈ 330–420) : le blanc des chiffres reste entier
    bright = lambda im: int((cv2.cvtColor(im[:, 320:430], cv2.COLOR_BGR2GRAY) > 200).sum())
    assert bright(masked) >= 0.95 * bright(img)
    # écusson rouge et rond jaune effacés
    sat = lambda im: int(((cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[..., 1] >= 110) & (im.max(axis=2) >= 70)
                          & (np.abs(cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[..., 0].astype(int) - 105) > 25)).sum())
    assert sat(img) > 2000 and sat(masked) < 100


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract requis")
@pytest.mark.parametrize("name,score,clock", [("row720_crest_89s.png", (3, 2), 271), ("row720_crest_0s.png", (2, 1), 360)])
def test_crest_banner_false_scores_become_the_real_one(monkeypatch, name, score, clock):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    text, _conf = ocr.ocr_image(_crop(name))
    parsed = ocr.parse_scoreboard_text(text)
    assert (parsed["home_score"], parsed["away_score"]) == score, text
    assert parsed["clock_seconds"] == clock


def _masked_reads(monkeypatch, first, plain_masked, variants):
    monkeypatch.setattr(ocr, "_logo_masked", lambda img: img)
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    monkeypatch.setattr(ocr, "_ocr_image_plain", lambda img: plain_masked)
    it = iter(variants)
    monkeypatch.setattr(ocr, "_ocr_once", lambda v, config="--psm 7": next(it, ("", 0.0)))
    return ocr._logo_masked_read(np.zeros((40, 200, 3), np.uint8), *first)


def test_score_straddling_the_clock_replaced_only_by_unanimous_rereads(monkeypatch):
    first = ("CE - 1@ 02 6:00 7", 0.6)
    better = _masked_reads(monkeypatch, first, ("2- 1 Q2 6:00", 0.6), [("2-1 Q2 6:00 |", 0.59)])
    assert better is not None and ocr.parse_scoreboard_text(better[0])["home_score"] == 2
    # une seule relecture propre : rien n'est changé
    assert _masked_reads(monkeypatch, first, ("2- 1 Q2 6:00", 0.6), []) is None
    # 1re lecture aux deux nombres AVANT le chrono : un autre score reste interdit
    assert _masked_reads(monkeypatch, ("'b3 - 2@ 02 4:43", 0.49), ("2 2 Q2 4:43", 0.6), [("2-2 Q2 4:43", 0.6)]) is None


def test_banner_with_clock_between_scores_keeps_its_reading(monkeypatch):
    # « 3 Q2 6:00 1 » : vraie disposition (chrono au centre) ; les relectures aussi de part et d'autre → rien changé
    first = ("E3 Q2 6:00 1@", 0.6)
    assert _masked_reads(monkeypatch, first, ("2 Q2 6:00 1", 0.7), [("2 Q2 6:00 1", 0.7)]) is None


def test_glued_zero_on_clean_two_digit_score(monkeypatch):
    first = ("2-10 Q2 5:35", 0.8)
    assert ocr._clean_score_read(first[0])
    better = _masked_reads(monkeypatch, first, ("2-1 Q2 5:35", 0.7), [("2-1 Q2 5:35", 0.75)])
    assert better is not None and ocr.parse_scoreboard_text(better[0])["away_score"] == 1
    # relectures qui confirment 2–10 : la lecture d'origine reste
    assert _masked_reads(monkeypatch, first, ("2-10 Q2 5:35", 0.7), [("2-10 Q2 5:35", 0.7)]) is None
    # une seule relecture propre, ou relectures en désaccord : rien n'est changé
    assert _masked_reads(monkeypatch, first, ("2-1 Q2 5:35", 0.7), []) is None
    assert _masked_reads(monkeypatch, first, ("2-1 Q2 5:35", 0.7), [("1-0 Q2 5:35", 0.7)]) is None
    # un vrai 12–10 relu 2–1 : les deux nombres changent, chacun « collé » ; refusé faute de deux relectures d'accord
    assert _masked_reads(monkeypatch, ("12-10 Q2 5:35", 0.8), ("2-1 Q2 5:35", 0.7), []) is None


def test_clean_single_digit_score_is_never_reread(monkeypatch):
    called = []
    monkeypatch.setattr(ocr, "_logo_masked", lambda img: called.append(1) or img)
    assert ocr._logo_masked_read(np.zeros((40, 200, 3), np.uint8), "3-2 Q2 4:56", 0.9) is None
    assert not called
