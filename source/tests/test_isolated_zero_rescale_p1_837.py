"""P1-837 : 0 isolé non détecté par le moteur du site (720p), nom coupé + 0, période collée au nom sans chrono."""
import numpy as np
import pytest

import services.scoreboard_ocr as so

IMG = np.zeros((64, 600, 3), np.uint8)


def _engine(monkeypatch, texts):
    """texts : lecture par largeur d'image (600 = échelle 1, 420 = 0,7, 900 = 1,5)."""
    seen = []

    def onnx(img):
        seen.append(img.shape[1])
        return texts.get(img.shape[1], ""), 0.9
    monkeypatch.setattr(so, "_onnx_image", onnx)
    return seen


def _read(teams=("Rouen", "Nice")):
    with so.known_team_names(*teams):
        return so._onnx_with_rescale(IMG)[0]


@pytest.mark.parametrize("first, again", [
    ("ROUEN 0 Q1 7:59 NICE", "ROUENO Q17:59 ONICE"),
    ("ROUEN1 Q1 4:11 NICE", "ROUEN1Q14:11 ONICE"),
    ("ROU Q1 7:59 NIC O", "ROUO Q1 7:59 NICO"),
])
def test_missing_zero_is_read_at_another_scale(monkeypatch, first, again):
    _engine(monkeypatch, {600: first, 420: again})
    assert _read() == again
    with so.known_team_names("Rouen", "Nice"):
        assert so.parse_scoreboard_text(again)["home_score"] is not None


@pytest.mark.parametrize("again", [
    "ROUEN 0 Q1 7:58 0 NICE",   # autre chrono
    "ROUEN 0 Q2 7:59 0 NICE",   # autre période
    "ROUEN 3 Q1 7:59 2 NICE",   # le nombre déjà lu a disparu
    "ROUEN 0 Q1 7:59 0 NICE 12",  # trois nombres
])
def test_disagreeing_second_read_is_ignored(monkeypatch, again):
    first = "ROUEN 0 Q1 7:59 NICE"
    _engine(monkeypatch, {600: first, 420: again, 900: again})
    assert _read() == first


@pytest.mark.parametrize("first, teams", [
    ("ROUEN 1 Q1 7:59 0 NICE", ("Rouen", "Nice")),  # déjà complet
    ("Q1 7:59 NICE", ("Rouen", "Nice")),            # une seule équipe : zone coupée
    ("ROUEN 0 Q1 7:59 NICE", ("", "")),             # équipes inconnues
    ("ROUEN NICE", ("Rouen", "Nice")),              # ni chrono ni période
])
def test_no_second_read_when_not_needed(monkeypatch, first, teams):
    seen = _engine(monkeypatch, {600: first})
    assert _read(teams) == first and seen == [600]


@pytest.mark.parametrize("text, expected", [
    ("OUENO Q1 ONICE", (1, 0, 0)),
    ("ROUEN O-ONICE Q1 7:59", (1, 0, 0)),
    ("ROUEN 5-3 NICEQ3", (3, 5, 3)),
])
def test_glued_texts_without_clock(text, expected):
    with so.known_team_names("Rouen", "Nice"):
        r = so.parse_scoreboard_text(text)
    assert (r["period"], r["home_score"], r["away_score"]) == expected


def test_team_whose_name_ends_with_o_is_not_cut():
    with so.known_team_names("Monaco", "Nice"):
        assert so.parse_scoreboard_text("ONACO Q1 7:59 3 NICE")["numbers"] == [3]
