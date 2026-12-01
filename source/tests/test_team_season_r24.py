import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as F

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.team_season import season_view, fr_date, effective_status


def fx(start, home, away, hs=None, as_=None, status="scheduled"):
    return F(start_text=start, home_team=home, away_team=away, home_score=hs, away_score=as_, status=status)


def test_next_match_uses_today_and_past_unscored_are_pending():
    now = datetime(2026, 12, 2, 10, 0)
    rows = [
        fx("2026-09-12 20:00", "Lille", "Granville Waterpolo"),                 # past, no score
        fx("2026-11-21 20:00", "Granville Waterpolo", "Choisy", 22, 11, "finished"),
        fx("2026-12-05 19:00", "Lille", "Granville Waterpolo"),
        fx("2027-01-09 20:00", "Nancy", "Granville Waterpolo"),
    ]
    view = season_view(rows, "granville", now)
    assert view["next"]["fixture"].start_text == "2026-12-05 19:00"
    assert len(view["pending"]) == 1 and view["pending"][0]["fixture"].start_text.startswith("2026-09-12")
    assert view["record"] == dict(played=1, won=1, lost=0, drawn=0, goals_for=22, goals_against=11, points=3)
    assert [r["status"] for r in view["ordered"]] == ["result_pending", "finished", "scheduled", "scheduled"]


def test_away_score_is_read_from_team_side():
    view = season_view([fx("2026-10-01 20:00", "Marseille", "Granville Waterpolo", 20, 4)], "granville", datetime(2026, 12, 1))
    assert view["played"][0]["us"] == 4 and view["played"][0]["outcome"] == "D"


def test_french_date_label():
    assert fr_date("2026-12-05 19:00") == "sam. 05/12/2026 · 19:00"
    assert fr_date("2026-12-05 19:00", False) == "sam. 05/12/2026"
    assert fr_date("") == "Date à confirmer"
    assert effective_status(fx("2026-12-05 19:00", "A", "B", status="postponed"), datetime(2026, 12, 6)) == "postponed"
