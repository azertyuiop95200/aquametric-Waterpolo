"""P1-566 : séance de tirs au but signalée EXPLICITEMENT au bandeau (« PSO 0:00 », « SHOOT-OUT », « SO 0:00 »).

Avant : une vidéo (ou une partie, ou un extrait YouTube) qui commence à la séance n'a aucune ligne de Q4 avant ; la règle
du chrono figé (P1-564) ne la voyait pas et chaque tir au but réussi devenait un but du match (sonde : 6 buts fabriqués).
Après : le libellé lu dans l'intervalle du changement suffit, jamais compté comme but du match.
"""
import pytest

from services.autonomous_engine import build_auto_summary, infer_candidates
from services.broadcast_status import is_shootout_status
from services.scoreboard_ocr import parse_scoreboard_text


def _run(lines):
    obs = [{"second": float(s), "ocr_confidence": 0.9, **parse_scoreboard_text(t)} for s, t in lines]
    return [c for c in infer_candidates(obs, []) if "goal" in c.event_type or "window" in c.event_type]


def _shootout(label, home, away, start=0):
    lines = []
    for s in range(start, start + 140, 3):
        k = (s - start) // 20
        lines.append((s, f"{label} 0:00 CNM {home + (k + 1) // 2}-{away + k // 2} GWP"))
    return lines


@pytest.mark.parametrize("label", ["PSO", "SHOOT-OUT", "SHOOTOUT", "SO", "PENALTY SHOOTOUT", "TIRS AU BUT"])
@pytest.mark.parametrize("base", [(0, 0), (10, 10)])
def test_video_starting_at_shootout_never_counts_match_goals(label, base):
    cands = _run(_shootout(label, *base))
    assert len(cands) == 6
    assert all(c.event_type.startswith("shootout_goal_candidate_") for c in cands)
    assert all(c.evidence["counting_rule"] == "penalty shootout: never a match goal" for c in cands)
    assert all(c.evidence["play_state"] == "penalty_shootout_label" for c in cands)
    assert all("à vérifier" in c.summary for c in cands)
    assert build_auto_summary([], [], cands)["goal_candidates"] == 0  # avant : 6


def test_single_labelled_change_is_a_shootout_goal():
    lines = [(s, "PSO 0:00 CNM 10-10 GWP") for s in range(0, 30, 3)]
    lines += [(s, "PSO 0:00 CNM 11-10 GWP") for s in range(30, 60, 3)]
    assert [c.event_type for c in _run(lines)] == ["shootout_goal_candidate_home"]


def test_buzzer_equaliser_before_labelled_shootout_kept():
    lines = [(s, f"Q4 0:{max(0, 30 - s):02d} CNM 9-10 GWP") for s in range(0, 40, 3)]
    lines += [(s, "Q4 0:00 CNM 10-10 GWP") for s in range(40, 60, 3)]
    lines += [(s, "PSO 0:00 CNM 10-10 GWP") for s in range(60, 80, 3)]
    lines += [(s, "PSO 0:00 CNM 11-10 GWP") for s in range(80, 100, 3)]
    assert [c.event_type for c in _run(lines)] == ["goal_candidate_home", "shootout_goal_candidate_home"]


def test_normal_play_unchanged():
    lines = [(s, f"Q2 5:{59 - s:02d} CNM 3-2 GWP") for s in range(0, 30, 3)]
    lines += [(s, f"Q2 5:{59 - s:02d} CNM 4-2 GWP") for s in range(30, 59, 3)]
    assert [c.event_type for c in _run(lines)] == ["goal_candidate_home"]


@pytest.mark.parametrize("text,expected", [
    ("PSO 0:00 CNM 11-10 GWP", True), ("SO 0:00 CNM 11-10 GWP", True), ("SO1 0:00 CNM 1-0 GWP", True),
    ("Séance de tirs au but CNM 3-2", True), ("PENALTY SHOOT-OUT", True),
    ("PENALTY Q3 4:12 CNM 5-4 GWP", False), ("PEN Q3 4:12 CNM 5-4 GWP", False), ("SOUTH Q1 7:00 0-0 NORTH", False),
    ("SO CNM 5-4 GWP", False), ("Q2 5:31 CNM 3-2 GWP", False), ("ASO 0:00 1-0", False),
])
def test_shootout_label_detection(text, expected):
    assert is_shootout_status(text) is expected
