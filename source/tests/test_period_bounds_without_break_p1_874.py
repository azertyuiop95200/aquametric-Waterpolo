"""P1-874 : la pause affichée avec le chrono figé (« Q1 0:00 », puis « Q2 8:00 ») n'est pas comptée dans la période."""
import pytest

from services.autonomous_engine import infer_periods
from services.scoreboard_refine import refine_period_changes

PLAY = {1: (60, 760), 2: (930, 1610), 3: (1800, 2500), 4: (2650, 3390)}  # jeu réel de chaque période (s)
DURATION = 3480


def _board(second, style="next", clock=True):
    """Tableau pendant le jeu ; entre deux périodes : « Q1 0:00 », puis « Q2 8:00 » (next) ou écran « END OF Q1 »."""
    base = {"second": round(float(second), 2), "home_score": 1, "away_score": 1, "ocr_confidence": .9, "raw_text": ""}
    for q, (a, b) in PLAY.items():
        if second < a:
            if style == "label" and q > 1:
                return {**base, "period": None, "clock_seconds": None, "is_break": True, "raw_text": f"END OF Q{q - 1}"}
            return {**base, "period": q, "clock_seconds": 480 if clock else None}
        if second <= b:
            return {**base, "period": q, "clock_seconds": round(480 * (b - second) / (b - a)) if clock else None}
        if second < b + 40 or q == 4:
            return {**base, "period": q, "clock_seconds": 0 if clock else None}


def _periods(step=40, **kw):
    first = [_board(s, **kw) for s in range(1, DURATION, step)]
    reads = []
    rows = refine_period_changes(first, lambda s: reads.append(s) or _board(s, **kw))
    assert len(reads) <= 30
    return {p["period"]: (p["start_second"], p["end_second"]) for p in infer_periods(rows, DURATION)}


@pytest.mark.parametrize("step", [23, 40, 50])
@pytest.mark.parametrize("style", ["next", "label"])
def test_bounds_follow_the_play(step, style):
    for q, (start, end) in _periods(step, style=style).items():
        assert abs(start - PLAY[q][0]) <= 5, (q, start)
        assert -step <= end - PLAY[q][1] <= step, (q, end)


def test_without_clock_a_break_screen_still_bounds_the_next_period():
    for q, (start, _end) in _periods(style="label", clock=False).items():
        assert q == 1 or 0 <= start - PLAY[q][0] <= 5


def _row(second, clock, home=3, period=4):
    return {"second": second, "home_score": home, "away_score": 3, "period": period, "clock_seconds": clock, "raw_text": ""}


def test_goal_shown_after_the_buzzer_and_shootout_stay_in_the_period():
    rows = [_row(0, 40), _row(20, 20), _row(40, 0), _row(50, 0), _row(60, 0, home=4), _row(90, 0, home=4)]
    assert infer_periods(rows, 100)[0]["end_second"] == 60


def test_stoppage_or_short_reading_changes_nothing():
    rows = [_row(0, 200), _row(30, 200), _row(60, 180), _row(90, 160)]  # vidéo commencée pendant un arrêt de jeu
    assert infer_periods(rows, 100)[0] | {"confidence": 0} == {"period": 4, "start_second": 0, "end_second": 90, "confidence": 0, "evidence_count": 4}
    assert infer_periods([_row(0, 480), _row(30, 480)], 40)[0]["end_second"] == 30
    assert infer_periods([_row(0, 480), _row(30, 450), _row(60, 420)], 70)[0]["start_second"] == 0
