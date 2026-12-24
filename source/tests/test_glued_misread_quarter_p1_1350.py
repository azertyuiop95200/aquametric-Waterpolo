"""P1-1350 : bandeau à petites lettres (~11 px en 360p, H.264 CRF 44) lu par RapidOCR, moteur du site en ligne.

RapidOCR supprime les espaces : « GRA 3 - 1 LIL Q2 5:20 » est lu « GRA3-1LIL025:20 » (Q lu 0, collé au chrono).
« 025:20 » n'était lu ni comme chrono ni comme période et l'image entière était perdue (2 lectures sur 16 sur le banc).
"""
from pathlib import Path

import pytest

import services.scoreboard_ocr as so

DATA = Path(__file__).parent / "data_rapid_banner"
TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


def _parse(text, teams=True):
    if teams:
        with so.known_team_names(*TEAMS):
            return so.parse_scoreboard_text(text)
    return so.parse_scoreboard_text(text)


@pytest.mark.parametrize("teams", [True, False])
@pytest.mark.parametrize("text, period", [
    ("GRA3-1LIL025:20", 2),
    ("GRA 3-1 LIL 025:20", 2),
    ("GRA3-1LILQ025:20", 2),
    ("GRA3-1LIL045:20", 4),
    ("GRA3:1LIL035:20", 3),
])
def test_quarter_misread_zero_glued_to_clock_is_read(text, period, teams):
    p = _parse(text, teams)
    assert (p["period"], p["clock_seconds"], p["home_score"], p["away_score"]) == (period, 320, 3, 1)


@pytest.mark.parametrize("text", [
    "GRA3LIL025:20",        # aucun score à tiret : le 0 pourrait être un score → rien deviné
    "GRA 3 LIL 1 025:20",   # idem, trois nombres
    "12025:20",             # derrière un chiffre : jamais touché
])
def test_glued_zero_without_dash_score_is_not_turned_into_a_period(text):
    p = _parse(text)
    assert p["period"] is None
    assert p["home_score"] is None


def test_real_period_label_elsewhere_wins():
    p = _parse("GRA3-1LIL025:20 Q2")
    assert p["period"] == 2
    assert (p["home_score"], p["away_score"]) == (3, 1)


def test_real_zone_small_letters_crf44_is_read(monkeypatch):
    """Vraie zone du banc (police DejaVu Sans Mono Bold 11 px, 360p, CRF 44, eau animée bruitée, à 40 s : 3–1, Q2 5:20)."""
    pytest.importorskip("rapidocr_onnxruntime")
    if so._onnx_engine() is None:
        pytest.skip("RapidOCR absent")
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    import cv2
    img = cv2.imread(str(DATA / "inline11px_crf44_q2_520_3_1.png"))
    with so.known_team_names(*TEAMS):
        text, _ = so.ocr_image(img)
        p = so.parse_scoreboard_text(text)
    assert (p["home_score"], p["away_score"]) == (3, 1)
    assert p["period"] in (2, None)


# --- chrono à point parasite devant un vrai chrono à deux-points ------------------------------------------------------

@pytest.mark.parametrize("text", ["GRA3 LIL2. 02.4:36", "GRA3 LIL2.02.4:36"])
def test_dotted_false_clock_before_real_colon_clock_is_not_removed(text):
    """Faux 3–36 à 86 % (bandeau trois lignes, 11 px, CRF 44) : « 2. 02 » était retiré comme chrono, « 36 » restait."""
    p = _parse(text, teams=False)
    assert p["clock_seconds"] == 276
    assert p["away_score"] != 36
    assert (p["home_score"], p["away_score"]) in ((3, 2), (None, None))


@pytest.mark.parametrize("text, clock", [
    ("GRA 3 - 1 LIL Q2 5.20", 320),     # chrono écrit avec un point, sans deux-points ailleurs : toujours retiré
    ("GRA 3 - 1 LIL Q4 0:45.3", 45),
    ("GRA 3 - 1 LIL Q4 45.3", 45),
])
def test_dotted_clock_alone_is_still_a_clock(text, clock):
    p = _parse(text, teams=False)
    assert (p["clock_seconds"], p["home_score"], p["away_score"]) == (clock, 3, 1)


def test_real_zone_three_lines_crf44_is_not_read_3_36(monkeypatch):
    pytest.importorskip("rapidocr_onnxruntime")
    if so._onnx_engine() is None:
        pytest.skip("RapidOCR absent")
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    import cv2
    img = cv2.imread(str(DATA / "three11px_crf44_q2_436_3_2.png"))
    with so.known_team_names(*TEAMS):
        text, _ = so.ocr_image(img)
        p = so.parse_scoreboard_text(text)
    assert (p["home_score"], p["away_score"]) in ((3, 2), (None, None))


# --- score à deux-points au centre, entre les deux noms connus ---------------------------------------------------------

@pytest.mark.parametrize("text, pair", [
    ("GRA 2 : 1 LIL 20 5:59", (2, 1)),          # bandeau clair, « 2Q » lu « 20 » : paire attendue 2–20 avant
    ("GRANVILLE 3 : 1 LILLE 30 5:59", (3, 1)),
])
def test_colon_score_between_known_names_is_the_expected_pair(text, pair):
    p = _parse(text)
    assert (p["home_score"], p["away_score"]) == pair


# --- période ordinale collée au nom qui précède -------------------------------------------------------------------------

@pytest.mark.parametrize("teams", [True, False])
@pytest.mark.parametrize("text", ["3GRAILIL2nd5:25", "3GRAILIL2nd 5:23", "2 GRAILIL2nd 5:32", "2GRATCIL2nd5:53"])
def test_ordinal_period_glued_to_a_name_is_never_a_score(text, teams):
    """Faux 3–2 / 2–2 à 80–95 % : le « 1 » est lu « I », le « 2 » de « 2nd » devenait le score de la seconde équipe."""
    p = _parse(text, teams)
    assert p["period"] == 2
    assert p["home_score"] is None


def test_ordinal_period_glued_keeps_the_real_score():
    p = _parse("3GRA1LIL2nd5:25")
    assert (p["period"], p["clock_seconds"], p["home_score"], p["away_score"]) == (2, 325, 3, 1)


def test_ordinal_glued_to_a_digit_is_untouched():
    assert _parse("GRA3LIL12nd", teams=False)["period"] is None


def test_real_zone_no_dash_crf44_is_not_read_3_2(monkeypatch):
    pytest.importorskip("rapidocr_onnxruntime")
    if so._onnx_engine() is None:
        pytest.skip("RapidOCR absent")
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    import cv2
    img = cv2.imread(str(DATA / "nodash11px_crf44_2nd_525_3_1.png"))
    with so.known_team_names(*TEAMS):
        text, _ = so.ocr_image(img)
        p = so.parse_scoreboard_text(text)
    assert (p["home_score"], p["away_score"]) in ((3, 1), (None, None)), text
