"""P2-860 : relectures du tableau en proportion du nombre de buts (match entier importé)."""
import random

import pytest

from services import rapid_match_analysis as rapid
from services.scoreboard_refine import refine_observations, score_gaps


def _match(goals, every=57, total=5400):
    def read(second):
        return {"second": float(second), "home_score": sum(second >= g for g in goals), "away_score": 0, "period": 1}
    return [read(s) for s in range(0, total, every)], read


@pytest.fixture(autouse=True)
def _default(monkeypatch):
    monkeypatch.delenv("AQUAMETRIC_OCR_REFINE_BUDGET", raising=False)


def test_every_goal_of_a_full_match_gets_a_narrow_window():
    goals = random.Random(4).sample(range(60, 5300, 60), 22)
    rows, read = _match(goals)
    budget = rapid._refine_budget(rows)
    assert 32 < budget <= 120
    assert not score_gaps(refine_observations(rows, read, budget=budget))  # toutes les fenêtres : 4 s au plus
    old = score_gaps(refine_observations(rows, read, budget=32))
    assert len(old) == len(goals)  # avant : aucune


@pytest.mark.parametrize("goals,expected", [(0, 32), (3, 32), (10, 50), (60, 120)])
def test_budget_is_bounded(goals, expected):
    rows, _ = _match([57 * k + 30 for k in range(goals)])
    assert rapid._refine_budget(rows) == expected


@pytest.mark.parametrize("value,expected", [("0", 0), ("12", 12), ("9999", 120), ("abc", 32), ("", 32)])
def test_forced_budget(monkeypatch, value, expected):
    monkeypatch.setenv("AQUAMETRIC_OCR_REFINE_BUDGET", value)
    assert rapid._refine_budget([]) == expected
