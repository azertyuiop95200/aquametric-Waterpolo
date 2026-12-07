"""P1-201 : l'événement générique « exclusion » est une exclusion COMMISE (comme le rapport mesuré et le moteur stats).

Avant : le tableau de bord de performance, la dimension Discipline, les métriques joueuse détaillées et les habitudes
de marque ne comptaient que « exclusion_committed » → exclusions saisies via « Exclusion » ignorées (0 concédée).
"""
from types import SimpleNamespace as NS

import pytest


def ev(second, kind, perspective="for"):
    return NS(id=second, second=second, event_type=kind, note="", player=None, player_id=None, confidence="CONFIRMED",
              source="manual", context_meta=NS(perspective=perspective, phase_tag="auto", quality_tag=""))


def test_performance_statboard_and_discipline_count_generic_exclusions():
    from services.performance_intelligence import _statboard, team_performance_report
    events = [ev(1, "exclusion"), ev(2, "exclusion_committed"), ev(3, "exclusion_earned")]
    assert _statboard(events)["exclusions_committed"] == 2
    report = team_performance_report(NS(events=events))
    discipline = next(d for d in report["dimensions"] if d["key"] == "Discipline / pressure")
    assert "2 concédées" in discipline["evidence"]


def test_player_deep_metrics_count_generic_exclusions():
    from services.player_deep_metrics import player_deep_metrics
    player = NS(id=7, name="X", cap_number=7, primary_role="")
    assert player_deep_metrics(player, [ev(1, "exclusion"), ev(2, "exclusion")])["exclusions_committed"] == 2


def test_scoring_patterns_discipline_counts_generic_exclusions():
    pytest.importorskip("sqlalchemy")
    from services.team_scoring_patterns import _current_side_report
    events = [ev(10, "exclusion"), ev(20, "exclusion"), ev(30, "exclusion")]
    report = _current_side_report(NS(id=1, events=events, media_artifacts=[], video_url=""), "for", "Nous", [])
    assert any(h["title"] == "Discipline défensive coûteuse" for h in report["negative_habits"])
