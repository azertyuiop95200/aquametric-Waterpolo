"""P1-561 : phase de compétition et numéro de rencontre affichés sur le bandeau.

(a) « SEMI-FINAL », « QUARTER FINAL », « 1/4 FINAL », « GRAND FINAL », « EURO 2026 FINAL » sur le bandeau d'un match en
cours étaient lus comme « fin de match » sur CHAQUE image : toutes les lectures bloquées, 4 buts → 1 (sonde) ; « 1/8 FINAL »
donnait un faux 1–8, « 1/4 FINAL » la période 1. (b) « MATCH 12 », « GAME 23 », « ROUND 2 », « J7 », « POOL 2 » : numéro lu
comme le score de l'équipe à domicile (12–1, 23–2 fabriqués). Sonde OCR Tesseract réelle (8 bandeaux × fond sombre/clair) :
6/16 justes avant, 16/16 après, 0 fabriqué.
"""
import os

import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr
from services.autonomous_engine import _status_kind, infer_candidates
from services.broadcast_status import is_final_status
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["home_score"], r["away_score"], r["is_final"]


@pytest.mark.parametrize("text,expected", [
    ("SEMI-FINAL Q2 5:31 CNM 3-2 GWP", (2, 3, 2, False)),
    ("QUARTER FINAL Q3 4:00 CNM 5-6 GWP", (3, 5, 6, False)),
    ("1/4 FINAL Q2 5:31 CNM 3-2 GWP", (2, 3, 2, False)),
    ("1/8 FINAL Q2 5:31 CNM 3 2 GWP", (2, 3, 2, False)),
    ("1/2 FINALE Q1 6:10 CNM 1-0 GWP", (1, 1, 0, False)),
    ("GRAND FINAL Q4 2:45 CNM 8-7 GWP", (4, 8, 7, False)),
    ("EURO 2026 FINAL Q2 5:31 CNM 3-2 GWP", (2, 3, 2, False)),
    ("FINAL Q2 5:31 CNM 3-2 GWP", (2, 3, 2, False)),
    ("FINAL 4 Q1 6:00 CNM 1 0 GWP", (1, 1, 0, False)),
    ("FINAL FOUR Q1 6:00 CNM 1-0 GWP", (1, 1, 0, False)),
])
def test_competition_stage_is_not_end_of_match(text, expected):
    assert _key(text) == expected


@pytest.mark.parametrize("text,score", [
    ("FINAL CNM 9-7 GWP", (9, 7)),
    ("Q4 0:00 CNM 9-7 GWP FINAL", (9, 7)),
    ("FULL TIME Q4 2:00 CNM 3-2 GWP", (3, 2)),
    ("FIN DU MATCH CNM 9-7 GWP", (9, 7)),
    ("SEMI-FINAL CNM 9-7 GWP FINAL SCORE", (9, 7)),
])
def test_real_end_of_match_still_final(text, score):
    r = parse_scoreboard_text(text)
    assert r["is_final"] is True
    assert (r["home_score"], r["away_score"]) == score


@pytest.mark.parametrize("text", [
    "MATCH 12 Q1 6:00 CNM 1 0 GWP", "GAME 23 Q1 6:00 CNM 1 0 GWP", "ROUND 2 Q1 6:00 CNM 1 0 GWP",
    "DAY 3 Q1 6:00 CNM 1 0 GWP", "MATCH N°12 Q1 6:00 CNM 1 0 GWP", "MATCH NO 12 Q1 6:00 CNM 1 0 GWP",
    "J7 Q1 6:00 CNM 1 0 GWP", "JOURNÉE 7 Q1 6:00 CNM 1 0 GWP", "journee 7 q1 6:00 cnm 1 0 gwp",
    "LEG 2 Q1 6:00 CNM 1 0 GWP", "GAME 4 CNM 1 0 GWP Q1 6:00", "POOL 2 Q1 6:00 CNM 1 0 GWP",
    "GROUP 4 Q1 6:00 CNM 1 0 GWP", "SEMI 1 Q1 6:00 CNM 1 0 GWP", "SEMI-FINAL 1 Q1 6:00 CNM 1 0 GWP",
])
def test_fixture_number_is_never_a_score(text):
    assert _key(text) == (1, 1, 0, False)


@pytest.mark.parametrize("text", ["FIN DU MATCH 9 7", "DAY 3-2", "CNM 9 7 GWP FINAL"])
def test_ambiguous_layouts_unchanged(text):
    # Comportement historique : rien deviné.
    r = parse_scoreboard_text(text)
    assert r["home_score"] is None and r["away_score"] is None


def test_is_final_status_helper():
    assert is_final_status("FINAL") is True
    assert is_final_status("Q4 0:00 FINAL") is True
    assert is_final_status("SEMI-FINAL Q2 5:31") is False
    assert is_final_status("FINAL Q2 5:31") is False
    assert is_final_status("SEMI-FINAL") is False
    assert _status_kind({"normalized_text": "SEMI-FINAL Q2 5:31 CNM 3-2 GWP"}) == "live_or_unknown"


def _truth(prefix, goals):
    def read_at(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        clock = 480 - int(second)
        return {"second": second, **parse_scoreboard_text(f"{prefix} Q1 {clock // 60}:{clock % 60:02d} CNM {h}-{a} GWP")}
    return read_at


@pytest.mark.parametrize("prefix", ["SEMI-FINAL", "1/4 FINAL", "GRAND FINAL", "EURO 2026 FINAL", "MATCH 12"])
def test_goals_of_a_cup_final_are_all_found(prefix):
    goals = [(30.0, "h"), (64.0, "a"), (90.0, "h"), (121.0, "h")]
    read = _truth(prefix, goals)
    sparse = [read(float(s)) for s in range(0, 150, 13)]
    refined = refine_observations(sparse, read, budget=40)
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 4  # avant : 1 seule (lectures toutes « fin de match »)
    for w, (t, _side) in zip(sorted(windows, key=lambda c: c.evidence["bracket_start_second"]), goals):
        assert w.evidence["bracket_start_second"] <= t <= w.evidence["bracket_end_second"] + 0.5
        assert w.evidence["bracket_end_second"] - w.evidence["bracket_start_second"] <= 4.0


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
def test_real_tesseract_stage_and_fixture_banners(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "tesseract")
    zones = [{"name": "band", "x": 20 / 1280, "y": 20 / 720, "w": 880 / 1280, "h": 50 / 720}]
    cases = [("SEMI-FINAL  Q2 5:31  CNM 3-2 GWP", (3, 2), False), ("1/8 FINAL  Q2 5:31  CNM 3 2 GWP", (3, 2), False),
             ("MATCH 12  Q1 6:00  CNM 1 0 GWP", (1, 0), False), ("GRAND FINAL  Q4 2:45  CNM 8-7 GWP", (8, 7), False),
             ("GAME 23  Q2 3:12  CNM 2 1 GWP", (2, 1), False), ("FINAL  CNM 9-7 GWP", (9, 7), True)]
    wrong = 0
    right = 0
    for text, score, final in cases:
        for dark in (True, False):
            obs = ocr.read_frame_observation(_Cap(_band(text, dark)), 1.0, zones)
            if obs is None or obs.home_score is None:
                continue
            if (obs.home_score, obs.away_score) == score and bool(obs.is_final) == final:
                right += 1
            else:
                wrong += 1
    assert wrong == 0 and right >= 10
