"""P1-869 : période mal lue plusieurs fois de suite. Avant : « Q1 → Q3 », « Q3 → Q1 », période 3 commencée à 195 s, « Q2 absente »."""
import pytest

from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import infer_candidates, infer_periods, without_period_spikes


def _rows(wrong=(), *, period=lambda t: 1 + t // 600, step=15, end=2400):
    rows = []
    for t in range(0, end, step):
        p = period(t)
        for a, b, value in wrong:
            p = value if a <= t < b else p
        rows.append({"second": float(t), "home_score": int(t >= 200), "away_score": int(t >= 1300), "period": p,
                     "clock_seconds": 599 - t % 600, "ocr_confidence": .9, "raw_text": "x"})
    return rows


def _changes(rows):
    return [(c.evidence["before_period"], c.evidence["after_period"]) for c in infer_candidates(rows, [])
            if c.event_type == "period_change_candidate"]


@pytest.mark.parametrize("wrong", [
    (195, 225, 3), (195, 240, 3), (300, 360, 4), (690, 735, 1), (1300, 1345, 4), (0, 45, 3), (2355, 2400, 1)])
def test_a_repeated_misread_period_creates_no_period(wrong):
    rows = _rows([wrong])
    assert _changes(rows) == [(1, 2), (2, 3), (3, 4)]
    clean = {p["period"]: p for p in infer_periods(_rows(), 2400)}
    for p in infer_periods(rows, 2400):  # au plus la durée de l'erreur, jamais une période étalée sur une autre
        assert abs(p["start_second"] - clean[p["period"]]["start_second"]) <= 60
        assert abs(p["end_second"] - clean[p["period"]]["end_second"]) <= 60
    found = infer_candidates(rows, [])
    out = analysis_diagnostics({"observations": rows, "candidates": [
        {"event_type": c.event_type, "evidence": c.evidence, "second": c.second} for c in found]}, [])
    assert out["missing_periods"] == [] and out["goals_reconciliation"]["missing"] == 0
    assert len([c for c in found if c.event_type.startswith(("goal_", "score_change_"))]) == 2


def test_real_sequences_are_left_alone():
    # Q2 filmée 45 s seulement, puis la suite ; parties dans le désordre ; vidéo arrêtée au début de Q2.
    short = _rows(period=lambda t: 1 if t < 600 else 2 if t < 645 else 3, end=1200)
    assert _changes(short) == [(1, 2), (2, 3)]
    disorder = _rows(period=lambda t: 1 if t < 600 else 3 if t < 900 else 2, end=1500)
    assert [r["period"] for r in without_period_spikes(disorder)] == [r["period"] for r in disorder]
    assert _changes(_rows(end=630)) == [(1, 2)]
