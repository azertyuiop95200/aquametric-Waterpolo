"""P2-830 : début de période affiné par des lectures réelles (avant : jusqu'à ~50 s trop tard sur un match entier)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.autonomous_engine import infer_periods
from services.scoreboard_refine import period_gaps, refine_period_changes

DURATION = 2400
STARTS = {1: 0, 2: 731, 3: 1409, 4: 1987}  # début réel de chaque période (s)


def _truth(second, unreadable=()):
    if any(a <= second < b for a, b in unreadable):
        return None
    q = max(q for q, start in STARTS.items() if second >= start)
    return {"second": second, "period": q, "clock_seconds": None, "home_score": 1, "away_score": 1,
            "raw_text": f"ROU 1 - 1 NIC Q{q}"}


def _first_pass(step=48, unreadable=()):
    return [r for r in (_truth(float(s), unreadable) for s in range(0, DURATION, step)) if r]


def test_period_starts_within_a_few_seconds():
    before = {p["period"]: p["start_second"] for p in infer_periods(_first_pass(), DURATION)}
    assert max(abs(before[q] - STARTS[q]) for q in STARTS) > 20
    reads = []
    rows = refine_period_changes(_first_pass(), lambda s: reads.append(s) or _truth(s))
    after = {p["period"]: p["start_second"] for p in infer_periods(rows, DURATION)}
    assert all(0 <= after[q] - STARTS[q] <= 4 for q in STARTS), after
    assert len(reads) <= 18
    assert [r["second"] for r in rows] == sorted(r["second"] for r in rows)
    assert not period_gaps(rows)


def test_action_at_the_start_of_a_period_is_in_that_period():
    from analytics.app_bridge import _clock_from_bounds, usable_period_bounds

    def period_at(rows, second):
        bounds = usable_period_bounds([{"start": p["start_second"], "end": p["end_second"], "number": p["period"]}
                                       for p in infer_periods(rows, DURATION)])
        return _clock_from_bounds(second, bounds)[0]
    assert period_at(_first_pass(), 1415) == 2  # faux : cette action est en Q3
    assert period_at(refine_period_changes(_first_pass(), _truth), 1415) == 3


def test_unreadable_break_is_never_interpreted():
    pause = [(700, 731), (1380, 1409)]
    rows = refine_period_changes(_first_pass(unreadable=pause), lambda s: _truth(s, pause))
    assert all(r["period"] == _truth(r["second"])["period"] for r in rows)
    after = {p["period"]: p["start_second"] for p in infer_periods(rows, DURATION)}
    assert all(after[q] >= STARTS[q] for q in STARTS)


def test_nothing_read_stops_quickly_and_changes_nothing():
    first, reads = _first_pass(), []
    rows = refine_period_changes(first, lambda s: reads.append(s))
    assert rows == first and len(reads) == 9  # 3 essais par changement de période


def test_isolated_wrong_period_backwards_or_no_budget_open_no_gap():
    spike = [{"second": s, "period": p} for s, p in ((0, 1), (40, 1), (80, 4), (120, 1), (160, 1))]
    assert period_gaps(spike) == []
    assert period_gaps([{"second": 0, "period": 3}, {"second": 50, "period": 1}]) == []
    assert refine_period_changes(_first_pass(), _truth, budget=0) == _first_pass()
