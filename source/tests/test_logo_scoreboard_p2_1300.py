"""P2-1300 : bandeau dont les équipes sont des LOGOS de couleur (écusson, rond, carré) collés au score, sans nom en texte.
Tesseract lisait le logo comme un caractère (« m2 mi Q2 6:00 » pour un bandeau empilé, « ‘12 - 1002 6:00 » pour
« [écusson] 2 - 1 [rond] Q2 6:00 ») : aucun score lu (ou 12–1). Relecture une seule fois, taches de couleur saturée
effacées ; jamais un autre score que celui déjà lu (sauf le chiffre parasite du logo), rien en cas de désaccord."""
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr

DATA = Path(__file__).parent / "data_logo_banner"
# Zones du bandeau découpées par le vrai moteur (scan_local_video) dans des vidéos H.264 de synthèse : eau animée
# bruitée, bandeau semi-transparent, police DejaVu Sans Mono Bold (passage 502). (fichier, score, chrono restant)
CROPS = [("stk360_0s.png", (2, 1), 360), ("stk720_38s.png", (3, 1), 322),
         ("row720_64s.png", (3, 2), 296), ("row360_89s.png", (3, 2), 271)]


def _crop(name):
    img = cv2.imread(str(DATA / name))
    assert img is not None
    return img


def test_logo_mask_erases_logos_but_not_text_or_large_surfaces():
    img = _crop("stk720_38s.png")
    masked = ocr._logo_masked(img)
    assert masked is not None
    # carrés de couleur (rouge en haut à gauche, jaune dessous) effacés
    sat = lambda im: (cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[..., 1] >= 110) & (im.max(axis=2) >= 70)
    logos = np.zeros(img.shape[:2], bool)
    logos[10:115, 20:70] = True
    assert sat(img)[logos].sum() > 1500 and sat(masked)[logos].sum() < 50
    # texte blanc gardé
    bright = lambda im: int((cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) > 200).sum())
    assert bright(masked) >= 0.9 * bright(img)
    # bandeau gris (aucune couleur) : rien à relire
    assert ocr._logo_masked(cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)) is None
    # fond de bandeau ROUGE sur toute la largeur : grande surface jamais effacée
    red = np.zeros((60, 300, 3), np.uint8)
    red[:] = (30, 30, 200)
    cv2.putText(red, "3 - 2 Q2 5:10", (10, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
    assert ocr._logo_masked(red) is None


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract requis")
@pytest.mark.parametrize("name,score,clock", CROPS)
def test_logo_banner_score_is_read(monkeypatch, name, score, clock):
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


def test_reread_never_changes_an_existing_score(monkeypatch):
    # 1re lecture « 3–2 » sale ; relecture propre « 2–2 » (le 3 perdu) : refusée, la lecture d'origine reste
    assert _masked_reads(monkeypatch, ("'b3 - 2@ 02 4:43", 0.49), ("~-2 2 Q2 4:43", 0.58), []) is None


def test_reread_removes_digit_read_on_glued_logo(monkeypatch):
    better = _masked_reads(monkeypatch, ("(12 - 1Q02 5:48", 0.47), ("2-1 Q2 5:48", 0.8), [])
    assert better is not None and ocr.parse_scoreboard_text(better[0])["home_score"] == 2


def test_disagreeing_clean_rereads_choose_nothing(monkeypatch):
    assert _masked_reads(monkeypatch, ("m2 mi Q2 6:00", 0.6), ("2 1 Q2 6:00", 0.9), [("2 4 Q2 6:00", 0.7)]) is None
    # relecture au chrono différent de la 1re lecture : ignorée
    assert _masked_reads(monkeypatch, ("m2 mi Q2 6:00", 0.6), ("2 1 Q2 5:00", 0.9), []) is None


def test_clean_first_read_costs_nothing(monkeypatch):
    def boom(img):
        raise AssertionError("aucune relecture attendue")
    monkeypatch.setattr(ocr, "_logo_masked", boom)
    assert ocr._logo_masked_read(np.zeros((40, 200, 3), np.uint8), "3 - 2 Q2 4:43", 0.9) is None
    assert ocr._logo_masked_read(np.zeros((40, 200, 3), np.uint8), "SUBSTITUTION", 0.9) is None
