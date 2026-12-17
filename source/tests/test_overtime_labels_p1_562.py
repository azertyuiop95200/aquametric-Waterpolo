"""P1-562 : libellés de prolongation sur le bandeau.

Avant : « ET1 2:00 CNM 10 9 GWP », « OVERTIME 1 … », « EXTRA TIME 1 … » → faux 1–10 ; « 2OT » → 2–10 ; « P5 », « PER 5 »,
« Q5 » → 5–10 ; « 1ST OT » → période 1 + faux 0–10 ; « OT 2:00 », « PROL 2:00 », « PROLONGATION 2:00 » : le « 2 » du
chrono pris pour le numéro de prolongation → chrono ET score perdus (aucune lecture pendant toute la prolongation).
Après : libellé retiré, chrono et score lus, période inconnue (rien deviné).
"""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr
from services.autonomous_engine import infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"]


@pytest.mark.parametrize("text", [
    "OT 2:00 CNM 10 9 GWP", "OT 2:00 CNM 10-9 GWP", "OT1 2:00 CNM 10 9 GWP", "OT 1 2:00 CNM 10 9 GWP",
    "ET1 2:00 CNM 10 9 GWP", "ET 1 2:00 CNM 10 9 GWP", "EXTRA TIME 1 2:00 CNM 10 9 GWP",
    "1ST OT 2:00 CNM 10 9 GWP", "2ND OT 2:00 CNM 10 9 GWP", "2OT 2:00 CNM 10 9 GWP", "P5 2:00 CNM 10 9 GWP",
    "PER 5 2:00 CNM 10 9 GWP", "Q5 2:00 CNM 10 9 GWP", "PROL 1 2:00 CNM 10 9 GWP", "PROLONGATION 2:00 CNM 10 9 GWP",
    "PROL 2:00 CNM 10 9 GWP", "PROL. 2 2:00 CNM 10 9 GWP", "CNM 10 9 GWP OT 2:00", "OVERTIME 2:00 CNM 10 9 GWP",
    "OVERTIME 1 2:00 CNM 10 9 GWP", "OVERTIME PERIOD 1 2:00 CNM 10 9 GWP", "1ST EXTRA TIME 2:00 CNM 10 9 GWP",
    "1ERE PROLONGATION 2:00 CNM 10 9 GWP", "1ère prolongation 2:00 cnm 10 9 gwp",
])
def test_overtime_label_never_a_score_nor_a_period(text):
    assert _key(text) == (None, 120, 10, 9)


@pytest.mark.parametrize("text,expected", [
    ("Q2 5:31 CNM 3 2 GWP", (2, 331, 3, 2)),
    ("Q4 0:45 CNM 10 9 GWP", (4, 45, 10, 9)),
    ("P2 5:31 CNM 3 2 GWP", (2, 331, 3, 2)),
    ("CNM 10 9 GWP Q4 0:45", (4, 45, 10, 9)),
    ("PERIOD 2 3 2 4:12", (2, 252, 3, 2)),
    ("2ND QUARTER 4:12 CNM 3 2 GWP", (2, 252, 3, 2)),
    ("LOT 2 Q1 6:00 CNM 1-0 GWP", (1, 360, 1, 0)),  # « LOT » n'est pas « OT »
])
def test_regular_periods_unchanged(text, expected):
    r = parse_scoreboard_text(text)
    assert (r["period"], r["clock_seconds"], r["home_score"], r["away_score"])[:2] == expected[:2]
    assert (r["home_score"], r["away_score"]) == expected[2:]


@pytest.mark.parametrize("label", ["ET1", "OVERTIME 1", "2OT", "P5", "OT", "PROLONGATION", "1ST OT"])
def test_overtime_goals_all_found(label):
    # Prolongation de 3:00 à 10-10 : 3 buts. Avant : lectures fausses (1–10, 5–10…) ou absentes (« OT 2:00 »).
    goals = [(20.0, "h"), (61.0, "a"), (130.0, "h")]

    def read(second):
        h = 10 + sum(1 for t, side in goals if side == "h" and second >= t)
        a = 10 + sum(1 for t, side in goals if side == "a" and second >= t)
        clock = 180 - int(second)
        return {"second": second, **parse_scoreboard_text(f"{label} {clock // 60}:{clock % 60:02d} CNM {h} {a} GWP")}

    sparse = [read(float(s)) for s in range(0, 170, 13)]
    refined = refine_observations(sparse, read, budget=40)
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 3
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
def test_real_tesseract_overtime_banners(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    zones = [{"name": "band", "x": 20 / 1280, "y": 20 / 720, "w": 880 / 1280, "h": 50 / 720}]
    cases = ["ET1  2:00  CNM 10 9 GWP", "OVERTIME 1  2:00  CNM 10 9 GWP", "2OT  2:00  CNM 10 9 GWP",
             "P5  2:00  CNM 10 9 GWP", "OT  2:00  CNM 10-9 GWP", "PROLONGATION  2:00  CNM 10-9 GWP",
             "1ST OT  2:00  CNM 10 9 GWP", "EXTRA TIME 1  2:00  CNM 10 9 GWP"]
    wrong = right = 0
    for text in cases:
        for dark in (True, False):
            obs = ocr.read_frame_observation(_Cap(_band(text, dark)), 1.0, zones)
            if obs is None or obs.home_score is None:
                continue
            if (obs.home_score, obs.away_score) == (10, 9):
                right += 1
            else:
                wrong += 1
    assert wrong == 0 and right >= 12
