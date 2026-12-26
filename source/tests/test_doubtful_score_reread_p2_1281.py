"""P2-1281 : bandeau CLAIR à séparateur « : » sous H.264 (« GRA 3 : 2 LIL ») : Tesseract lisait « GRA 33:2LIL 2Q 1:44 »
(deux-points lu « 3 ») et, un chrono étant lu, aucun autre prétraitement n'était tenté alors que le seuillage d'Otsu
lisait « GRA 3: 2 LIL 2Q 1:44 ». Un score d'au moins 20 buts déclenche la relecture par les deux prétraitements
suivants ; seule une lecture sous 20 buts (propre ou d'une confiance au moins égale) la remplace."""
import numpy as np

import services.scoreboard_ocr as ocr


def _run(monkeypatch, reads):
    calls = []

    def fake(variant, config="--psm 7"):
        calls.append(config)
        return reads[min(len(calls), len(reads)) - 1]

    monkeypatch.setattr(ocr, "_ocr_once", fake)
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    with ocr.known_team_names(["Gra"], ["Lil"]):
        text, conf = ocr.ocr_image(np.zeros((60, 300, 3), np.uint8))
        parsed = ocr.parse_scoreboard_text(text)
    return (parsed["home_score"], parsed["away_score"]), conf, calls


def test_doubtful_score_is_reread_and_replaced(monkeypatch):
    score, conf, calls = _run(monkeypatch, [("GRA 33:2LIL 2Q 1:44", 0.46), ("| GRA 33:2 LIL 2Q 1:44:", 0.585),
                                            ("| GRA 3: 2 LIL 2Q 1:44", 0.647)])
    assert score == (3, 2) and conf == 0.647


def test_lower_confidence_unclean_reread_does_not_replace(monkeypatch):
    score, _conf, _calls = _run(monkeypatch, [("GRA 33:2LIL 2Q 1:44", 0.70), ("GRA 3: 2 LIL 2Q 1:44", 0.40),
                                              ("GRA 3: 2 LIL 2Q 1:44", 0.50)])
    assert score == (33, 2)  # lecture d'origine gardée : rien deviné


def test_plausible_clean_score_costs_no_extra_reading(monkeypatch):
    score, _conf, calls = _run(monkeypatch, [("GRA 3 - 2 LIL Q2 1:44", 0.80)])
    assert score == (3, 2) and calls == ["--psm 7"]
    # vrai score élevé, aucune autre lecture sous 20 buts : gardé
    score, _conf, calls = _run(monkeypatch, [("GRA 21 - 2 LIL Q4 0:44", 0.80)])
    assert score == (21, 2) and len(calls) == 3
