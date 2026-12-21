"""Tableaux joueuses (séance vidéo, workspace détaillé) : pas de ligne vide ni de couverture
gonflée pour des candidats non confirmés (P2-74, passage 44)."""
from types import SimpleNamespace as NS

from premium_product_routes import _deep_workspace_players
from video_session_routes import _player_rows


def _event(event_type, confidence, player_id, second=10.0):
    return NS(event_type=event_type, confidence=confidence, source="auto", second=second,
              player_id=player_id, context_meta=None, note="", id=None)


def _match():
    a = NS(id=1, name="Alice", cap_number=4, primary_role="perimeter")
    b = NS(id=2, name="Berthe", cap_number=7, primary_role="centre")
    events = [
        _event("goal", "CONFIRMED", 1, 5),
        _event("touch", "CONFIRMED", 1, 6),
        _event("goal", "PROBABLE", 2, 8),      # candidat seul : pas de ligne pour Berthe
        _event("shot_on_target", "CANDIDATE", 2, 9),
    ]
    return NS(events=events, team=NS(players=[a, b]))


def test_video_session_rows_skip_players_with_only_candidates_and_sort_by_touches():
    rows = _player_rows(_match())
    assert [r["name"] for r in rows] == ["Alice"]
    assert rows[0]["goals"] == 1


def test_deep_workspace_rows_and_attribution_use_confirmed_events_only():
    rows, _totals, coverage = _deep_workspace_players(_match())
    assert [r["name"] for r in rows] == ["Alice"]
    assert coverage == {"assigned": 2, "total": 2, "pct": 100.0}


def test_player_metrics_api_attribution_counts_confirmed_events_only(monkeypatch):
    import player_metrics_routes as routes

    match = _match()
    match.id, match.opponent, match.team.name = 1, "B", "A"
    monkeypatch.setattr(routes, "_owned_match", lambda *a, **k: match)
    monkeypatch.setattr(routes, "sequence_gallery", lambda *a, **k: [])
    payload = routes.player_metrics(1, request=None, db=None)
    assert payload["attribution"]["events_total"] == 2
    assert payload["attribution"]["events_assigned"] == 2
    assert payload["attribution"]["unconfirmed_excluded"] == 2
