"""P1-1345 : bandeau à logos EMPILÉS (« [carré rouge] 3 / [carré jaune] 1 / Q2 5:29 ») en 360p sous forte compression
(H.264 CRF 44) : Tesseract lisait « TE \\5 1 Q2 5:29 » (logo lu « TE », le 3 lu « \\5 ») → 5–1 à 75 %, au-dessus du seuil de
retenue (65 %). Les relectures sans les logos lisent « 3 1 2 5:29 » (« Q » de la période perdu) et « 2 1 » : aucune n'est
substituée (règle P2-1300 : jamais un autre score), mais la 1re lecture, non propre et contredite, n'est plus présentée
comme sûre (confiance ramenée à 50 %)."""
import shutil
from pathlib import Path

import cv2
import pytest

import services.scoreboard_ocr as ocr

DATA = Path(__file__).parent / "data_logo_banner"


def test_period_digit_before_clock_is_read_as_the_period_already_read():
    first = ocr.parse_scoreboard_text("TE \\5 1 Q2 5:29")
    assert (first["period"], first["clock_seconds"]) == (2, 329)
    assert ocr._period_digit_before_clock("3 1 2 5:29", first) == "3 1 Q2 5:29"
    # autre chrono, autre chiffre, période déjà lue : rien n'est touché
    assert ocr._period_digit_before_clock("3 1 2 5:38", first) == "3 1 2 5:38"
    assert ocr._period_digit_before_clock("3 1 4 5:29", first) == "3 1 4 5:29"
    assert ocr._period_digit_before_clock("3 1 Q2 5:29", first) == "3 1 Q2 5:29"
    # 1re lecture sans période : jamais deviné
    assert ocr._period_digit_before_clock("3 1 2 5:29", ocr.parse_scoreboard_text("5 1 5:29")) == "3 1 2 5:29"


def test_unclean_read_contradicted_by_every_clean_reread_loses_its_confidence(monkeypatch):
    calls = iter([("TE \\5 1 Q2 5:29", 0.746), ("3 1 2 5:29", 0.93)])
    monkeypatch.setattr(ocr, "_logo_masked", lambda img: img)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")  # une seule relecture
    monkeypatch.setattr(ocr, "_ocr_image_plain", lambda img: next(calls))
    text, conf = ocr.ocr_image(cv2.imread(str(DATA / "stk360_0s.png")))
    assert text == "TE \\5 1 Q2 5:29"  # rien de substitué
    assert conf == 0.5 < 0.65


def test_unclean_read_confirmed_or_without_clean_reread_keeps_its_confidence(monkeypatch):
    img = cv2.imread(str(DATA / "stk360_0s.png"))
    monkeypatch.setattr(ocr, "_logo_masked", lambda im: im)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    # relecture illisible : aucune preuve contraire, lecture et confiance gardées
    calls = iter([("TE \\5 1 Q2 5:29", 0.746), ("2 a", 0.6)])
    monkeypatch.setattr(ocr, "_ocr_image_plain", lambda im: next(calls))
    assert ocr.ocr_image(img) == ("TE \\5 1 Q2 5:29", 0.746)
    # relecture propre du même score : remplacée par la lecture propre (comportement P2-1300 inchangé)
    calls = iter([("TE \\5 1 Q2 5:29", 0.746), ("5 1 Q2 5:29", 0.9)])
    assert ocr.ocr_image(img) == ("5 1 Q2 5:29", 0.9)


def test_clean_first_read_is_never_reread_nor_lowered(monkeypatch):
    img = cv2.imread(str(DATA / "stk360_0s.png"))
    calls = iter([("3 1 Q2 5:29", 0.8), ("2 1 Q2 5:29", 0.95)])
    monkeypatch.setattr(ocr, "_logo_masked", lambda im: im)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    monkeypatch.setattr(ocr, "_ocr_image_plain", lambda im: next(calls))
    assert ocr.ocr_image(img) == ("3 1 Q2 5:29", 0.8)


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract requis")
def test_real_stacked_logo_zone_crf44_is_not_a_confident_wrong_score(monkeypatch):
    """Zone découpée par le vrai moteur (scan_local_video) dans la vidéo de synthèse du banc (360p, CRF 44, 30,3 s,
    vrai score 3–1). Quel que soit le texte lu, aucun autre score n'est présenté au-dessus du seuil de retenue."""
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    text, conf = ocr.ocr_image(cv2.imread(str(DATA / "stk360_crf44_30s.png")))
    parsed = ocr.parse_scoreboard_text(text)
    if parsed["home_score"] is not None and (parsed["home_score"], parsed["away_score"]) != (3, 1):
        assert conf < 0.65, (text, conf)


def test_logo_noise_tokens():
    assert ocr._logo_noise_tokens("— 2 il 4 Q2 5:56")
    assert ocr._logo_noise_tokens("2 o Hl Q2 5:49")
    assert not ocr._logo_noise_tokens("GRA 3 - 1 LIL Q2 5:56")
    assert not ocr._logo_noise_tokens("3 1 2nd 5:56") and not ocr._logo_noise_tokens("3 - 1 Q 2 5:56")


def test_clean_read_with_logo_noise_is_checked_but_never_replaced(monkeypatch):
    img = cv2.imread(str(DATA / "stk360_0s.png"))
    monkeypatch.setattr(ocr, "_logo_masked", lambda im: im)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    # contredite : texte gardé, confiance sous le seuil
    calls = iter([("— 2 il 4 Q2 5:56", 0.66), ("2 1 Q2 5:56", 0.95)])
    monkeypatch.setattr(ocr, "_ocr_image_plain", lambda im: next(calls))
    assert ocr.ocr_image(img) == ("— 2 il 4 Q2 5:56", 0.5)
    # confirmée : rien ne change (pas même le texte)
    calls = iter([("— 2 il 4 Q2 5:56", 0.66), ("2 4 Q2 5:56", 0.95)])
    assert ocr.ocr_image(img) == ("— 2 il 4 Q2 5:56", 0.66)
    # sous le seuil : jamais relue
    calls = iter([("— 2 il 4 Q2 5:56", 0.6), ("2 1 Q2 5:56", 0.95)])
    assert ocr.ocr_image(img) == ("— 2 il 4 Q2 5:56", 0.6)


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract requis")
def test_real_stacked_logo_zone_720_crf44_is_not_a_confident_wrong_score(monkeypatch):
    """Zone réelle du banc (720p, CRF 44, 3,3 s, vrai score 2–1) lue « — 2 il 4 Q2 5:56 » (2–4 à 66 %) avant P1-1345."""
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    text, conf = ocr.ocr_image(cv2.imread(str(DATA / "stk720_crf44_3s.png")))
    parsed = ocr.parse_scoreboard_text(text)
    if parsed["home_score"] is not None and (parsed["home_score"], parsed["away_score"]) != (2, 1):
        assert conf < 0.65, (text, conf)
