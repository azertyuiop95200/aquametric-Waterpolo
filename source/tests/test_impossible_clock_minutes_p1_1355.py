"""P1-1355 : bandeau clair « GRA 3 : 1 LIL  2Q 5:20 » à petites lettres (13 px, 360p, CRF 38) lu par RapidOCR (moteur du
site en ligne) « GRA3:1LIL 205:20 » à 95–97 % : « 2Q » lu « 20 » et collé au chrono → chrono à trois chiffres de minutes,
impossible, et l'image entière perdue (8 images sur 16 sans lecture sur le banc)."""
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
@pytest.mark.parametrize("text, clock, pair", [
    ("GRA2:1LIL205:53", 353, (2, 1)),
    ("GRA3:1LIL 205:20", 320, (3, 1)),
    ("GRA 3:1 LIL205:20", 320, (3, 1)),
    ("GRA3-1LIL 205:20", 320, (3, 1)),
])
def test_three_digit_minutes_are_split_from_the_clock(text, clock, pair, teams):
    p = _parse(text, teams)
    assert p["clock_seconds"] == clock
    assert (p["home_score"], p["away_score"]) == pair
    assert p["period"] is None  # « 20 » : « 2Q » mal lu ou chrono de possession — jamais deviné


def test_without_a_dash_score_nothing_becomes_a_score():
    p = _parse("GRA 2 LIL 205:53")
    assert p["home_score"] is None


@pytest.mark.parametrize("text, clock", [("GRA 3 - 1 LIL Q1 10:00", 600), ("1Q10:00 GRA 0-0 LIL", 600)])
def test_ten_minute_clocks_are_untouched(text, clock):
    assert _parse(text, teams=False)["clock_seconds"] == clock


def test_real_zone_clear_band_13px_is_read(monkeypatch):
    pytest.importorskip("rapidocr_onnxruntime")
    if so._onnx_engine() is None:
        pytest.skip("RapidOCR absent")
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    import cv2
    img = cv2.imread(str(DATA / "clear13px_crf38_2q_520_3_1.png"))
    with so.known_team_names(*TEAMS):
        text, _ = so.ocr_image(img)
        p = so.parse_scoreboard_text(text)
    assert (p["home_score"], p["away_score"]) == (3, 1), text
    assert p["clock_seconds"] == 320, text
