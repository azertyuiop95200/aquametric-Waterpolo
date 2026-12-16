"""P1-551 : bandeau en ligne « Q1 7:28  28  CNM 1  0 GWP » (chrono de possession NON étiqueté, score SANS tiret).

Avant : la zone « haut gauche » (0–42 %) coupait le bandeau entre les deux nombres du score (« Q1 7:28 28 CNM 1 ») et la
zone « haut large » lisait « 28 CNM 1 0 GWP » : faux 28–1, 25–1, 21–1 à chaque image (le score réel 1–0 jamais lu).
(a) une zone qui coupe l'incrustation fixe est remplacée par une zone non coupée qui la contient ; (b) trois nombres
propres, le premier isolé AVANT le premier nom d'équipe, les deux autres côte à côte après lui : la paire est le score ;
(c) « JQ1 7:33 » / « §Q1 7:37 » (caractère parasite collé au vrai libellé) : période 1, jamais un nombre du score."""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr
from services.scoreboard_ocr import parse_scoreboard_text
from services.vision_baseline import _refine_overlay_rect_info, _scoreboard_candidates, _SCOREBOARD_REGIONS


def _hs(text):
    r = parse_scoreboard_text(text)
    return r["home_score"], r["away_score"]


@pytest.mark.parametrize("text,expected", [
    ("Q1 7:28 28 CNM 1 0 GWP", (1, 0)),
    ("ty 7:40 28 CNM 1 0 GWP", (1, 0)),
    ("Q3 2:05 14 FRA 7 6 ESP", (7, 6)),
])
def test_leading_unlabeled_shot_clock_then_adjacent_pair(text, expected):
    assert _hs(text) == expected


@pytest.mark.parametrize("text,expected", [
    # Chrono de possession APRÈS le score : règle historique (deux premiers nombres).
    ("Q2 5:00 CNM 3 GWP 2 12", (3, 2)),
    ("CNM 0 0 GWP Q1 7:34 28", (0, 0)),
    # Nom d'équipe avant le nombre isolé : rien ne dit que c'est un chrono de possession, on ne devine pas.
    ("Q2 5:00 HOME 28 CNM 1 0 GWP", (28, 1)),
    # Deux nombres seulement : inchangé.
    ("Q1 7:28 CNM 1 0 GWP", (1, 0)),
])
def test_other_layouts_unchanged(text, expected):
    assert _hs(text) == expected


def test_isolated_number_above_shot_clock_range_is_not_dropped():
    # 35 ne peut pas être un chrono de possession (30 s au plus) : règle historique.
    assert _hs("Q1 7:28 35 CNM 1 0 GWP") == (35, 1)


@pytest.mark.parametrize("text", ["JQ1 7:33 21 CNM 1 0 GWP", "§Q1 7:37 25 CNM 1 0 GWP", "Qi 7:40 28 CNM 1 0 GWP"])
def test_junk_glued_to_period_label(text):
    r = parse_scoreboard_text(text)
    assert r["period"] == 1
    assert (r["home_score"], r["away_score"]) == (1, 0)


_RNG = np.random.default_rng(7)
_CROWD = cv2.GaussianBlur(_RNG.integers(0, 255, (150, 4000, 3)).astype(np.uint8), (5, 5), 0)


def _frame(i: int, crowd: bool = True) -> np.ndarray:
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = (170, 120, 40)
    if crowd:
        off = (i * 137) % 2700
        img[:150] = _CROWD[:, off:off + 1280]
    cv2.rectangle(img, (10, 20), (800, 80), (30, 30, 30), -1)
    cv2.putText(img, f"Q1 7:{40 - i % 30:02d}", (20, 62), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
    cv2.putText(img, f"{28 - i % 20}", (230, 62), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 200, 255), 2)
    cv2.putText(img, "CNM 1  0 GWP", (420, 62), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
    return img


def _right_px(c):
    return (c.x + c.w) * 1280


@pytest.mark.parametrize("crowd", [True, False])
def test_zone_cutting_the_band_is_replaced_by_a_containing_zone(crowd):
    frames = [_frame(i, crowd) for i in range(12)]
    _rect, cut = _refine_overlay_rect_info(frames, _SCOREBOARD_REGIONS["top_left"])
    assert cut
    cands = _scoreboard_candidates(frames)
    top = [c for c in cands if c.y < 0.5]
    # Toutes les zones lues en haut à gauche contiennent le score entier (jusqu'à la fin de « GWP »).
    end = 420 + cv2.getTextSize("CNM 1  0 GWP", cv2.FONT_HERSHEY_SIMPLEX, 1.0, 2)[0][0]
    assert top and all(_right_px(c) >= end for c in top if c.x < 0.3), [(c.name, _right_px(c)) for c in top]
    assert "top_left" not in [c.name for c in cands]


def test_band_inside_the_zone_is_not_cut():
    """Incrustation entièrement dans la zone (P2-548) : pas de coupure, zone gardée."""
    frames = []
    for i in range(12):
        img = np.zeros((720, 1280, 3), np.uint8)
        img[:] = (170, 120, 40)
        off = (i * 137) % 2700
        img[:150] = _CROWD[:, off:off + 1280]
        cv2.rectangle(img, (10, 10), (330, 110), (30, 30, 30), -1)
        cv2.putText(img, "CNM 2", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
        cv2.putText(img, "GWP 1", (20, 95), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2)
        frames.append(img)
    _rect, cut = _refine_overlay_rect_info(frames, _SCOREBOARD_REGIONS["top_left"])
    assert not cut
    assert _scoreboard_candidates(frames)[0].name == "top_left"


class _Cap:
    def __init__(self, frame):
        self.frame = frame

    def set(self, *_):
        return True

    def read(self):
        return True, self.frame


@pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")
def test_real_tesseract_reads_the_true_score(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    frames = [_frame(i) for i in range(12)]
    zones = [{"name": c.name, "x": c.x, "y": c.y, "w": c.w, "h": c.h} for c in _scoreboard_candidates(frames)]
    wrong = 0
    right = 0
    for i in (0, 3, 5):
        obs = ocr.read_frame_observation(_Cap(frames[i]), float(i), zones)
        if obs is None or obs.home_score is None:
            continue
        if (obs.home_score, obs.away_score) == (1, 0):
            right += 1
        else:
            wrong += 1
    assert wrong == 0 and right >= 2


def test_trailing_dot_glued_to_score_digit():
    # Sonde réelle : « Q1 6:52 22 CNM 1. 1 GWP » donnait 22–1.
    assert _hs("Q1 6:52 22 CNM 1. 1 GWP") == (1, 1)
    assert _hs("Q2 4:12 CNM 3. GWP 2") == (3, 2)
    # Chronos de dernière minute inchangés.
    assert parse_scoreboard_text("Q1 0:45.3 CNM 2 1")["clock_seconds"] == 45
    assert parse_scoreboard_text("Q4 45.3 CNM 2 1")["clock_seconds"] == 45


def _low_contrast_crowd_frame(i: int) -> np.ndarray:
    """Public PEU contrasté (écart-type temporel < 25, non retiré par la règle du P2-548) au-dessus et au-dessous d'un
    bandeau encadré : la marge verticale ramenait ce public dans la zone (« | | | » lus par Tesseract)."""
    img = np.zeros((540, 960, 3), np.uint8)
    img[:] = (170, 120, 40)
    off = (i * 50) % 2700
    band = _CROWD[:110, off:off + 960].astype(np.int16)
    img[:110] = np.clip(127 + (band - 127) // 4, 0, 255).astype(np.uint8)
    cv2.rectangle(img, (8, 15), (600, 60), (30, 30, 30), -1)
    cv2.putText(img, f"Q1 7:{40 - i % 30:02d}", (15, 47), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 255, 255), 2)
    cv2.putText(img, "CNM 1  0 GWP", (315, 47), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
    return img


def test_framed_band_gets_no_margin_beyond_its_border():
    frames = [_low_contrast_crowd_frame(i) for i in range(20)]
    rect, _cut = _refine_overlay_rect_info(frames, _SCOREBOARD_REGIONS["top_wide"])
    y1, y2 = rect[1] * 540, (rect[1] + rect[3]) * 540
    x1, x2 = rect[0] * 960, (rect[0] + rect[2]) * 960
    # Cadre du bandeau : y 15–60, x 8–600 (à 2 px près) ; plus de bande de public au-dessus / au-dessous / à gauche.
    assert 12 <= y1 <= 18 and 57 <= y2 <= 64, (y1, y2)
    assert 5 <= x1 <= 11, x1
    # À droite, le fond uni du bandeau (sans public) : le score entier reste dans le cadre.
    assert x2 >= 315 + cv2.getTextSize("CNM 1  0 GWP", cv2.FONT_HERSHEY_SIMPLEX, 0.75, 2)[0][0], x2


def test_unframed_overlay_keeps_its_margin_for_the_clock_seconds():
    """Incrustation SANS cadre (texte sur l'eau) : la marge du P2-548 reste (secondes du chrono qui changent)."""
    frames = []
    for i in range(12):
        img = np.zeros((720, 1280, 3), np.uint8)
        img[:] = (170, 120, 40)
        cv2.putText(img, "CNM 2 GWP 1", (40, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
        frames.append(img)
    rect, cut = _refine_overlay_rect_info(frames, _SCOREBOARD_REGIONS["top_left"])
    assert not cut
    assert rect[0] * 1280 <= 40 - 20 and rect[1] * 720 <= 40 - 10


def _row(second, h, a):
    return {"second": second, "home_score": h, "away_score": a, "period": 1, "clock_seconds": 480 - int(second),
            "is_replay": False, "is_break": False, "is_final": False, "ocr_confidence": 0.8}


def test_wrong_first_reading_does_not_hide_every_goal():
    """Sonde réelle : premières lectures 10–0 puis 27–0 (chrono de possession mal séparé), puis 0–0 relu : la première
    lecture, confirmée d'office, devenait la référence et AUCUN des 4 buts n'était repéré."""
    from services.autonomous_engine import infer_candidates
    rows = [_row(0.0, 10, 0), _row(3.4, 27, 0), _row(6.8, 0, 0), _row(13.6, 0, 0), _row(27.2, 0, 0),
            _row(30.6, 1, 0), _row(34.0, 1, 0), _row(40.8, 1, 0), _row(61.3, 1, 0), _row(64.7, 1, 1),
            _row(68.1, 1, 1), _row(71.5, 2, 1), _row(74.9, 2, 1), _row(119.1, 2, 1), _row(122.5, 2, 2),
            _row(136.1, 2, 2)]
    goals = [c.to_dict() for c in infer_candidates(rows, []) if c.event_type.startswith("goal_candidate")]
    assert [(g["evidence"]["before"], g["evidence"]["after"]) for g in goals] == [
        ([0, 0], [1, 0]), ([1, 0], [1, 1]), ([1, 1], [2, 1]), ([2, 1], [2, 2])]


def test_true_first_reading_followed_by_unconfirmed_lower_spike_is_kept():
    """Première lecture juste (2–1) et UNE lecture plus basse isolée (1–1, non relue) : la référence reste 2–1."""
    from services.autonomous_engine import infer_candidates
    rows = [_row(0.0, 2, 1), _row(5.0, 1, 1), _row(10.0, 2, 1), _row(15.0, 2, 1), _row(30.0, 3, 1),
            _row(35.0, 3, 1), _row(40.0, 3, 1)]
    goals = [c.to_dict() for c in infer_candidates(rows, []) if c.event_type.startswith("goal_candidate")]
    assert [(g["evidence"]["before"], g["evidence"]["after"]) for g in goals] == [([2, 1], [3, 1])]
