"""P1-208 : action d'une joueuse de l'effectif stockée « neutral » (données d'avant P1-207)
→ comptée « Notre équipe » partout (stats d'équipe, ligne joueuse, rapport), sans migration."""
from types import SimpleNamespace as NS

from services.event_perspective import event_perspective


def _event(eid, etype, perspective, player_id=None, second=10.0):
    return NS(id=eid, match_id=1, second=second, event_type=etype, player_id=player_id,
              player=None, confidence="CONFIRMED", source="manual", note="",
              context_meta=NS(perspective=perspective, phase_tag="auto", quality_tag=""))


def test_rule():
    assert event_perspective(_event(1, "goal", "neutral", player_id=7)) == "for"
    assert event_perspective(_event(1, "goal", "neutral")) == "neutral"
    assert event_perspective(_event(1, "goal", "against", player_id=7)) == "against"
    assert event_perspective(_event(1, "goal", " FOR ")) == "for"
    assert event_perspective(NS(context_meta=None, player_id=None)) == "for"


def test_match_statistics_team_and_player_row():
    from services.match_statistics import build_match_statistics
    player = NS(id=7, name="A", cap_number=5, primary_role="field")
    events = [_event(1, "goal", "neutral", player_id=7), _event(2, "goal", "for", player_id=7, second=20)]
    match = NS(events=events, team=NS(players=[player]))
    stats = build_match_statistics(match)
    row = next(r for r in stats["players"] if r["id"] == 7)
    assert row["events"] == 2
    assert stats["for"]["goals"] == 2


def test_measurement_report_groups_under_for():
    from services.measurement_report import match_statistics
    events = [_event(1, "goal", "neutral", player_id=7), _event(2, "goal", "neutral")]
    payload = match_statistics(NS(events=events))
    sides = {(p["perspective"], p["player_id"]) for p in payload["players"]}
    assert ("for", 7) in sides
    assert ("neutral", None) in sides


def test_reporting_counts_legacy_neutral_for_us():
    from services.reporting import _perspective
    assert _perspective(_event(1, "goal", "neutral", player_id=3)) == "for"


def test_ultimate_analytics_counts_legacy_neutral_for_us():
    from services.ultimate_analytics import _events_for
    events = [_event(1, "goal", "neutral", player_id=7), _event(2, "goal", "neutral")]
    assert [e.id for e in _events_for(events, "for")] == [1]
