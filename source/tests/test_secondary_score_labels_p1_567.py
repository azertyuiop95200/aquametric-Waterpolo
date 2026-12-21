"""P1-567 : score secondaire étiqueté (cumul aller-retour, série, match aller) affiché à côté du score du match.

Avec un score du match SANS tiret (« Q3 4:12 CNM 5 4 GWP AGG 12-10 »), la seule paire « a-b » du bandeau était prise pour
le score (règle P2-550) : faux 12–10 ; une série ou un match aller FIGÉ (« SERIES 1-1 », « 1ST LEG 9-8 ») devenait le
score de chaque image et faisait disparaître tous les buts du match. Sonde (5 dispositions × 17 libellés) : 46 lectures
fausses avant, 0 après (hors « TOTAL », ambigu, laissé tel quel).
"""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr
from services.autonomous_engine import infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations

LABELS = ["AGG 12-10", "AGG. 12-10", "AGGREGATE 12-10", "ON AGG 12-10", "(AGG 12-10)", "AGG 12 10", "CUMUL 12-10",
          "SERIES 1-1", "SERIES 1 1", "SÉRIE 1-0", "1ST LEG 9-8", "1ST LEG 9 8", "FIRST LEG 9-8", "ALLER 9-8",
          "MATCH ALLER 9-8", "RETOUR 9-8", "(12-10)", "GAME 2 SERIES 1-0"]


def _score(text):
    r = parse_scoreboard_text(text)
    return r["home_score"], r["away_score"], r["period"], r["clock_seconds"]


@pytest.mark.parametrize("label", LABELS)
@pytest.mark.parametrize("layout", ["Q3 4:12 CNM 5 4 GWP {}", "{} Q3 4:12 CNM 5 4 GWP", "Q3 4:12 CNM 5 4 GWP\n{}",
                                    "Q3 4:12 CNM 5-4 GWP {}", "{} Q3 4:12 CNM 5-4 GWP"])
def test_secondary_score_is_never_the_match_score(layout, label):
    assert _score(layout.format(label)) == (5, 4, 3, 252)


def test_secondary_score_without_period_or_clock_is_never_read():
    # Avant : « 1ST » lu comme période 1 et 9–8 comme score.
    assert _score("CNM 5 4 GWP 1ST LEG 9-8")[:3] == (None, None, None)


def test_end_screen_with_aggregate_now_read():
    r = parse_scoreboard_text("CNM 5-4 GWP FINAL (AGG 12-10)")
    assert (r["home_score"], r["away_score"], r["is_final"]) == (5, 4, True)


@pytest.mark.parametrize("text,expected", [
    ("Q3 4:12 CNM 5-4 GWP (3-2)", (5, 4)),
    ("Q3 4:12 CNM (5-4) GWP", (5, 4)),          # seule paire : gardée
    ("Q2 3:00 SERIE A CNM 3 2 GWP", (3, 2)),     # nom de championnat, pas une série
    ("Q2 3:00 ALLER CNM 3 2 GWP", (3, 2)),
    ("Q1 7:00 CNM 2 1 GWP", (2, 1)),
])
def test_unlabelled_layouts_unchanged(text, expected):
    assert _score(text)[:2] == expected


def _truth(label, goals, base=(0, 0)):
    def read_at(second):
        h = base[0] + sum(1 for t, side in goals if side == "h" and second >= t)
        a = base[1] + sum(1 for t, side in goals if side == "a" and second >= t)
        clock = 480 - int(second)
        return {"second": second,
                **parse_scoreboard_text(f"Q1 {clock // 60}:{clock % 60:02d} CNM {h} {a} GWP {label}")}
    return read_at


@pytest.mark.parametrize("label", ["SERIES 1-1", "1ST LEG 9-8", "AGG 12-10"])
def test_goals_of_a_second_leg_are_all_found(label):
    goals = [(30.0, "h"), (64.0, "a"), (90.0, "h"), (121.0, "h")]
    read = _truth(label, goals)
    sparse = [read(float(s)) for s in range(0, 150, 13)]
    refined = refine_observations(sparse, read, budget=40)
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 4  # avant : 0 (série / aller figés) ou buts sur le mauvais score
    for w, (t, _side) in zip(sorted(windows, key=lambda c: c.evidence["bracket_start_second"]), goals):
        assert w.evidence["bracket_start_second"] <= t <= w.evidence["bracket_end_second"] + 0.5


class _Cap:
    def __init__(self, frame):
        self.frame = frame

    def set(self, *_):
        return True

    def read(self):
        return True, self.frame


def _band(text, dark):
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = (170, 120, 40)
    bg, fg = ((20, 20, 20), (255, 255, 255)) if dark else ((235, 235, 235), (10, 10, 10))
    cv2.rectangle(img, (20, 20), (900, 70), bg, -1)
    cv2.putText(img, text, (30, 58), cv2.FONT_HERSHEY_SIMPLEX, 1.0, fg, 2, cv2.LINE_AA)
    return img


@pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")
def test_real_tesseract_second_leg_banners(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    zones = [{"name": "band", "x": 20 / 1280, "y": 20 / 720, "w": 880 / 1280, "h": 50 / 720}]
    cases = [("Q3 4:12  CNM 5 4 GWP  AGG 12-10", (5, 4)), ("Q2 5:31  CNM 3 2 GWP  SERIES 1-1", (3, 2)),
             ("Q1 6:00  CNM 1 0 GWP  1ST LEG 9-8", (1, 0)), ("Q4 2:45  CNM 8 7 GWP  (AGG 15-14)", (8, 7))]
    wrong = right = 0
    for text, score in cases:
        for dark in (True, False):
            obs = ocr.read_frame_observation(_Cap(_band(text, dark)), 1.0, zones)
            if obs is None or obs.home_score is None:
                continue
            if (obs.home_score, obs.away_score) == score:
                right += 1
            else:
                wrong += 1
    assert wrong == 0 and right >= 6
