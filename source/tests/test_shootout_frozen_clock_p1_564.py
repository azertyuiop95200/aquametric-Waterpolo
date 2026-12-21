"""P1-564 : séance de tirs au but affichée au bandeau avec le chrono de Q4 figé à « 0:00 ».

Avant : chaque tir au but réussi devenait un « but candidat » confirmé (10-10 → 13-13 : 6 buts du match fabriqués).
Après : plusieurs changements de score pendant que le chrono reste à 0:00 en fin de match, à partir d'une égalité =
« tir au but réussi (séance) », jamais compté comme but du match. But à la sirène (un seul changement), égalisation à la
sirène et fins de Q1–Q3 inchangés.
"""
from services.autonomous_engine import build_auto_summary, infer_candidates
from services.event_labels import event_label
from services.scoreboard_ocr import parse_scoreboard_text


def _run(lines):
    obs = [{"second": float(s), "ocr_confidence": 0.9, **parse_scoreboard_text(t)} for s, t in lines]
    return [c for c in infer_candidates(obs, []) if "goal" in c.event_type or "window" in c.event_type]


def _end_of_q4(score, until=40, period="Q4"):
    return [(s, f"{period} 0:{max(0, 30 - s):02d} CNM {score} GWP") for s in range(0, until, 3)]


def _shootout_lines(start=60, label="Q4"):
    lines = []
    for s in range(start, start + 140, 3):
        k = (s - start) // 20
        lines.append((s, f"{label} 0:00 CNM {10 + (k + 1) // 2}-{10 + k // 2} GWP"))
    return lines


def test_shootout_goals_are_never_match_goals():
    cands = _run(_end_of_q4("10-10", 60) + _shootout_lines())
    assert len(cands) == 6
    assert all(c.event_type.startswith("shootout_goal_candidate_") for c in cands)
    assert all(c.evidence["counting_rule"] == "penalty shootout: never a match goal" for c in cands)
    assert all("jamais compté comme but du match" in c.summary for c in cands)
    summary = build_auto_summary([], [], cands)
    assert summary["goal_candidates"] == 0  # avant : 6
    assert "hors score du match" in event_label(cands[0].event_type)
    assert "à vérifier" in event_label(cands[0].event_type)


def test_shootout_after_overtime_with_unknown_period():
    # Prolongation (période inconnue, P1-562) qui se termine à 0:00 puis séance.
    lines = _end_of_q4("9-9", 40)[:3]
    lines += [(s, f"OT1 0:{max(0, 90 - s):02d} CNM 10-10 GWP") for s in range(40, 120, 3)]
    lines += _shootout_lines(130, "OT1")
    cands = _run(lines)
    assert [c.event_type.startswith("shootout_") for c in cands].count(True) == 6
    assert not any(c.event_type.startswith("goal_candidate") and c.second > 130 for c in cands)


def test_single_buzzer_goal_still_a_goal():
    cands = _run(_end_of_q4("10-10") + [(s, "Q4 0:00 CNM 11-10 GWP") for s in range(40, 90, 3)])
    assert [c.event_type for c in cands] == ["goal_candidate_home"]


def test_buzzer_equaliser_kept_then_shootout():
    lines = (_end_of_q4("9-10") + [(s, "Q4 0:00 CNM 10-10 GWP") for s in range(40, 60, 3)]
             + [(s, "Q4 0:00 CNM 11-10 GWP") for s in range(60, 80, 3)]
             + [(s, "Q4 0:00 CNM 11-11 GWP") for s in range(80, 100, 3)])
    assert [c.event_type for c in _run(lines)] == [
        "goal_candidate_home", "shootout_goal_candidate_home", "shootout_goal_candidate_away"]


def test_end_of_earlier_period_unchanged():
    lines = (_end_of_q4("3-3", period="Q2") + [(s, "Q2 0:00 CNM 4-3 GWP") for s in range(40, 60, 3)]
             + [(s, "Q2 0:00 CNM 4-4 GWP") for s in range(60, 80, 3)])
    assert [c.event_type for c in _run(lines)] == ["goal_candidate_home", "goal_candidate_away"]


def test_running_clock_between_changes_is_not_a_shootout():
    lines = [(s, f"Q4 0:{max(0, 59 - s):02d} CNM 10-10 GWP") for s in range(0, 20, 3)]
    lines += [(s, f"Q4 0:{max(0, 59 - s):02d} CNM 11-10 GWP") for s in range(20, 40, 3)]
    lines += [(s, f"Q4 0:{max(0, 59 - s):02d} CNM 11-11 GWP") for s in range(40, 58, 3)]
    lines += [(s, "Q4 0:00 CNM 11-11 GWP") for s in range(60, 90, 3)]
    assert [c.event_type for c in _run(lines)] == ["goal_candidate_home", "goal_candidate_away"]
