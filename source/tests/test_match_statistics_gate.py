"""Workspace detaillé : même porte de preuve que le rapport principal (P1-116)."""
from types import SimpleNamespace as NS

from services.match_statistics import build_match_statistics
from services.ratings import calculate_player_rating


def _event(event_type, confidence, source="auto", player_id=None):
    return NS(event_type=event_type, confidence=confidence, source=source,
              player_id=player_id, context_meta=None, note="")


def test_unconfirmed_candidates_never_become_statistics():
    match = NS(events=[_event("goal", "PROBABLE"), _event("shot_off_target", "CANDIDATE")], team=None)
    stats = build_match_statistics(match)
    assert stats["for"] == {}
    assert stats["against"] == {}
    assert stats["coverage"]["confirmed_rows"] == 0
    assert stats["coverage"]["excluded_unverified_events"] == 2
    assert stats["coverage"]["level"] == "partial_tagging"


def test_only_confirmed_or_verified_events_are_counted():
    match = NS(events=[
        _event("goal", "CONFIRMED", "manual"),
        _event("goal", "VERIFIED"),
        _event("goal", "HIGH"),          # niveau d'un candidat automatique, pas une validation
        _event("goal", "", "manual"),    # saisie manuelle non validée : exclue comme partout ailleurs
        _event("shot_off_target", "CONFIRMED", "manual"),
    ], team=None)
    stats = build_match_statistics(match)
    assert stats["for"]["goals"] == 2
    assert stats["for"]["shots"] == 3
    assert stats["coverage"]["excluded_unverified_events"] == 2


def test_player_rating_without_verified_actions_is_withheld():
    rating, _, evidence = calculate_player_rating([_event("goal", "PROBABLE")], role="perimeter")
    detail = evidence["__evaluation__"]
    # calculate_player_rating garde 50.0 par compatibilité : l'appelant doit lire detail["rated"].
    assert rating == 50.0
    assert detail["rated"] is False and detail["overall"] is None
