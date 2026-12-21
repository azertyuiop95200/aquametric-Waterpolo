"""P1-824 : textes collés par le moteur de lecture du site (RapidOCR), relevés sur des bandeaux à vérité connue."""
import pytest

from services.scoreboard_ocr import known_team_names, parse_scoreboard_text


def _read(text, names=None):
    if names:
        with known_team_names(*names):
            out = parse_scoreboard_text(text)
    else:
        out = parse_scoreboard_text(text)
    return out["period"], out["clock_seconds"], (out["home_score"], out["away_score"])


@pytest.mark.parametrize("text,want", [
    ("ROUEN1Q14:11 O NICE", (1, 251, (1, 0))),        # avant : chrono 14:11 (impossible), période inconnue
    ("ROUEN1Q12:17 1NICE", (1, 137, (1, 1))),
    ("ROU1-0NICQ14:11", (1, 251, (1, 0))),
    ("ROUEN1-1NICEQ12:17", (1, 137, (1, 1))),
    ("ROUEN3Q2 5:12 2 NICE", (2, 312, (3, 2))),
    ("ROUENO-ONICE 1erQT7:59", (1, 479, (0, 0))),     # avant : période inconnue
    ("ROUEN1-1NICE lerQT2:17", (1, 137, (1, 1))),
    ("ROUEN3-2NICE 2eQT4:39", (2, 279, (3, 2))),
])
def test_glued_period_and_clock_are_separated(text, want):
    assert _read(text) == want


@pytest.mark.parametrize("text,want", [
    ("1Q10:00 CNM 1 0 GWP", (None, 600, (1, 0))),     # « 1Q » suivi de 10 min : pas de période « Q1 0:00 » inventée
    ("CNM 3 Qt 5:31 GWP 2", (None, 331, (3, 2))),     # P1-553 : le score 3 n'est pas la période
    ("JQ1 7:33 CNM 1 GWP 2", (1, 453, (1, 2))),       # P1-551
])
def test_other_layouts_are_unchanged(text, want):
    assert _read(text) == want


@pytest.mark.parametrize("text,want", [
    ("ROUENO Q17:59 ONICE", (1, 479, (0, 0))), ("ROUO Q17:59 NICO", (1, 479, (0, 0))),
    ("ROU1 Q14:11 NICO", (1, 251, (1, 0))), ("ROUEN1Q14:11 ONICE", (1, 251, (1, 0))),
])
def test_zero_read_as_letter_o_glued_to_a_known_team(text, want):
    assert _read(text, ("Rouen", "Nice")) == want
    assert _read(text)[2] == (None, None)             # noms inconnus : rien deviné


def test_team_name_that_really_ends_with_o_is_not_a_zero():
    assert _read("ROMEO Q17:59 NICO", ("Romeo", "Nicosie"))[2] == (None, None)
    assert _read("TORO 2 Q17:59 3 NICE", ("Toronto", "Nice"))[2] == (2, 3)


def test_score_glued_to_one_known_team_only():
    assert _read("ROUENO-O NICE Q17:59", ("Rouen", "Nice")) == (1, 479, (0, 0))
    assert _read("ROUEN2-O NICE Q26:33", ("Rouen", "Nice")) == (2, 393, (2, 0))


def test_small_banner_clock_stays_inside_the_crop_p1_825():
    """P1-825 : bandeau en petits caractères (hauteur ~10 px) : le cadre va jusqu'au bout du chrono qui change."""
    import cv2
    import numpy as np

    from services import vision_baseline as vb
    rng, frames, right = np.random.default_rng(3), [], 0
    for i in range(30):
        img = np.clip(np.full((540, 960, 3), (170, 120, 40), np.int16) + rng.integers(-12, 13, (540, 960, 1)), 0, 255).astype(np.uint8)
        cv2.rectangle(img, (20, 15), (330, 42), (40, 20, 15), -1)
        clock = 479 - 37 * (i % 10) - i
        text = f"ROU 1 - 0 NIC     Q1 {clock // 60}:{clock % 60:02d}"
        cv2.putText(img, text, (28, 34), cv2.FONT_HERSHEY_DUPLEX, .42, (255, 255, 255), 1, cv2.LINE_AA)
        right = 28 + cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, .42, 1)[0][0]
        frames.append(cv2.imdecode(cv2.imencode(".jpg", img, [1, 80])[1], 1))
    rect, _cut = vb._refine_overlay_rect_info(frames, (0.0, 0.0, 0.42, 0.2))
    assert (rect[0] + rect[2]) * 960 >= right
