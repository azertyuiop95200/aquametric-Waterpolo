"""P1-1335 : banc du bandeau sous le moteur du site en ligne (RapidOCR, ``AQUAMETRIC_OCR_BACKEND=rapidocr``).

Les sondes P2-1280 à P2-1310 n'avaient tourné que sous Tesseract. Sous RapidOCR, trois bandeaux 360p n'étaient JAMAIS lus
(0 score sur 8 images, Tesseract 8/8) :
- zone d'une ligne de ~21 px de haut : seul « P25:35 » vu (« GRANVILLE 3 - 1 LILLE P2 5:35 ») → zone agrandie et relue ;
- chrono de possession collé au chrono de jeu : « Q25:3505GRA3-1LIL » → séparé avant la lecture ;
- bandeau à logos sans nom (« [logo] 3 / [logo] 1 / Q2 5:36 ») : chiffres isolés vus seulement agrandis ×2.
"""
from pathlib import Path

import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as so

DATA = Path(__file__).parent / "data_rapid_banner"
TEAMS = (["GRANVILLE", "GRA"], ["LILLE", "LIL"])


# --- lecture du texte -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Q25:3505GRA3-1LIL", "Q2 5:3505GRA 3-1 LIL", "Q2 5:3505 GRA3-1LIL"])
def test_shot_clock_glued_to_game_clock_is_split(text):
    p = so.parse_scoreboard_text(text)
    assert (p["period"], p["clock_seconds"], p["home_score"], p["away_score"]) == (2, 335, 3, 1)


@pytest.mark.parametrize("text", [
    "Q25:3545GRA3-1LIL",  # 45 : pas un chrono de possession
    "5:3505",             # rien après : jamais touché
    "Q25:3505 GRA",       # aucun score à tiret après le nom
])
def test_glued_digits_without_name_and_score_are_not_split(text):
    assert so._CLOCK_GLUED_SHOT_RE.sub(r"\1 \2", text) == text


# --- agrandissement des petites zones (moteur simulé, lecture par largeur d'image) -------------------------------------

def _engine(monkeypatch, texts):
    seen = []

    def onnx(img):
        seen.append(img.shape[1])
        return texts.get(img.shape[1], ""), 0.9
    monkeypatch.setattr(so, "_onnx_image", onnx)
    return seen


def test_thin_band_is_read_again_enlarged(monkeypatch):
    img = np.zeros((21, 251, 3), np.uint8)
    big = so._small_band_upscaled(img).shape[1]
    assert big > 251 * 2.5
    _engine(monkeypatch, {251: "P25:35", big: "VILLE 3 - 1 LILLE P2 5:35"})
    with so.known_team_names(*TEAMS):
        assert so._onnx_with_rescale(img)[0] == "VILLE 3 - 1 LILLE P2 5:35"


def test_thin_band_keeps_the_first_read_when_enlarged_read_is_worse(monkeypatch):
    img = np.zeros((31, 242, 3), np.uint8)
    big = so._small_band_upscaled(img).shape[1]
    _engine(monkeypatch, {242: "GRA2:1LIL 2Q6:20", big: "GRA2:1LIL 206:20"})
    with so.known_team_names(*TEAMS):
        assert so._onnx_with_rescale(img)[0] == "GRA2:1LIL 2Q6:20"


def test_band_high_enough_is_never_enlarged(monkeypatch):
    img = np.zeros((40, 600, 3), np.uint8)
    assert so._small_band_upscaled(img) is img
    seen = _engine(monkeypatch, {600: "GRA 3 - 1 LIL Q2 5:35"})
    with so.known_team_names(*TEAMS):
        assert so._onnx_with_rescale(img)[0] == "GRA 3 - 1 LIL Q2 5:35"
    assert seen == [600]


def test_logo_band_without_names_is_read_at_double_scale(monkeypatch):
    img = np.zeros((79, 120, 3), np.uint8)
    _engine(monkeypatch, {120: "Q2 5:36", 240: "3 1 Q2 5:36"})
    with so.known_team_names(*TEAMS):
        assert so._onnx_with_rescale(img)[0] == "3 1 Q2 5:36"


@pytest.mark.parametrize("again", ["3 1 Q2 5:35", "3 1 Q3 5:36", "3 1 12 Q2 5:36"])
def test_logo_band_disagreeing_double_scale_read_is_ignored(monkeypatch, again):
    img = np.zeros((79, 120, 3), np.uint8)
    _engine(monkeypatch, {120: "Q2 5:36", 240: again})
    with so.known_team_names(*TEAMS):
        assert so._onnx_with_rescale(img)[0] == "Q2 5:36"


def test_logo_band_is_not_read_again_without_known_teams(monkeypatch):
    img = np.zeros((79, 120, 3), np.uint8)
    seen = _engine(monkeypatch, {120: "Q2 5:36", 240: "3 1 Q2 5:36"})
    assert so._onnx_with_rescale(img)[0] == "Q2 5:36" and seen == [120]


# --- vraies zones découpées par le moteur dans la sonde (H.264 CRF 38, 360p) ------------------------------------------

def _real_engine():
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except Exception:
        pytest.skip("RapidOCR absent (installé par scripts/install_dependencies.py en CI et sur le site)")
    if so._onnx_engine() is None:
        pytest.skip("RapidOCR indisponible")


@pytest.mark.parametrize("name, period, clocks", [
    ("bottom360_p2_536_3_1.png", 2, {335, 336}),
    ("possession360_q2_535_3_1.png", 2, {335}),
    ("logo_stacked360_q2_536_3_1.png", 2, {336}),
])
def test_real_360p_bands_are_read_by_the_site_engine(monkeypatch, name, period, clocks):
    _real_engine()
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "rapidocr")
    img = cv2.imread(str(DATA / name))
    with so.known_team_names(*TEAMS):
        text, _conf = so.ocr_image(img)
        p = so.parse_scoreboard_text(text)
    assert (p["home_score"], p["away_score"], p["period"]) == (3, 1, period), text
    assert p["clock_seconds"] in clocks, text
