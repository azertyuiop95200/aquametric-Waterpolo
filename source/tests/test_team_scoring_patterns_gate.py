"""Habitudes de marque : seuls les événements confirmés comptent (P1-118)."""
from types import SimpleNamespace as NS

from services.team_scoring_patterns import _side_events


def test_scoring_patterns_ignore_unconfirmed_events():
    against = NS(perspective="against", phase_tag="auto", quality_tag="")
    match = NS(events=[
        NS(second=3, event_type="goal", confidence="PROBABLE", context_meta=None),
        NS(second=2, event_type="goal", confidence="CONFIRMED", context_meta=None),
        NS(second=1, event_type="goal", confidence="VERIFIED", context_meta=against),
        NS(second=4, event_type="goal", confidence="CANDIDATE", context_meta=against),
    ])
    assert [e.second for e in _side_events(match, "for")] == [2]
    assert [e.second for e in _side_events(match, "against")] == [1]
