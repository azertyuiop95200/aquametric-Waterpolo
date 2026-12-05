"""Fiches joueuses, workspace et rapport de performance : même porte de preuve (P3-6, passage 44)."""
from types import SimpleNamespace as NS

from services.performance_intelligence import player_match_breakdown, team_performance_report
from services.player_deep_metrics import player_deep_metrics
from services.player_premium_metrics import build_player_premium_metrics


def _event(event_type, confidence, second=10.0, player_id=7):
    return NS(event_type=event_type, confidence=confidence, source="auto", second=second,
              player_id=player_id, context_meta=None, note="", id=None)


CANDIDATES = [_event("goal", "PROBABLE", 5), _event("shot_on_target", "CANDIDATE", 9), _event("goal", "HIGH", 12)]
CONFIRMED = [_event("goal", "CONFIRMED", 20), _event("shot_off_target", "VERIFIED", 30)]


def test_player_deep_metrics_ignore_unconfirmed_candidates():
    player = NS(id=7, name="A", cap_number=4, primary_role="perimeter")
    only_candidates = player_deep_metrics(player, CANDIDATES)
    mixed = player_deep_metrics(player, CANDIDATES + CONFIRMED)
    reference = player_deep_metrics(player, CONFIRMED)
    assert only_candidates["event_count"] == 0
    assert only_candidates["goals"] == 0
    assert only_candidates["shots"] == 0
    assert mixed == reference
    assert mixed["goals"] == 1


def test_premium_metrics_and_breakdown_ignore_unconfirmed_candidates():
    board = build_player_premium_metrics(CANDIDATES)["statboard"]
    assert board.get("goals", 0) == 0
    assert build_player_premium_metrics(CANDIDATES + CONFIRMED)["statboard"] == build_player_premium_metrics(CONFIRMED)["statboard"]
    evaluation = {"rated": False, "dimensions": {}}
    assert player_match_breakdown(CANDIDATES, evaluation)["statboard"].get("goals", 0) == 0


def test_team_performance_report_counts_only_confirmed_events():
    with_candidates = team_performance_report(NS(events=CANDIDATES + CONFIRMED))
    reference = team_performance_report(NS(events=list(CONFIRMED)))
    assert with_candidates["statboard"] == reference["statboard"]
    assert with_candidates["event_count"] == 2
