"""P1-198 : un événement au camp « Neutre / incertain » (perspective=neutral) n'est crédité à aucune équipe.

Avant : le rapport « ultimate » (analyse par lien, page performance), le rapport de performance d'équipe et les
schémas de marque comptaient ces événements dans NOTRE équipe (filtre « != against »), alors que le rapport mesuré,
la tactique et le rapport principal les écartent (filtre « == for ») → totaux contradictoires dans le même match.
"""
from types import SimpleNamespace

import pytest

from services.ultimate_analytics import ultimate_event_report, ultimate_match_report


def ev(second, kind, perspective="for", meta=True):
    return SimpleNamespace(
        second=second, event_type=kind, note="", player_id=None, confidence="CONFIRMED", match_id=1,
        context_meta=SimpleNamespace(phase_tag="even_attack", perspective=perspective, quality_tag="") if meta else None,
    )


EVENTS = [
    ev(10, "goal", "for"),
    ev(20, "goal", "neutral"),          # camp incertain : ne doit pas devenir « notre » but
    ev(25, "shot_off_target", "neutral"),
    ev(30, "goal", "against"),
    ev(40, "shot_on_target", "for"),
    ev(50, "goal", "for", meta=False),  # sans contexte = notre équipe (comportement historique conservé)
    ev(60, "goal", ""),                 # camp vide = notre équipe
    ev(70, "goal", " FOR "),            # casse / espaces tolérés
]


def test_ultimate_report_does_not_credit_uncertain_side_to_team():
    team = ultimate_event_report(EVENTS, "for")["basic"]
    opp = ultimate_event_report(EVENTS, "against")["basic"]
    assert team["goals"] == 4
    assert team["shots"] == 5
    assert opp["goals"] == 1
    # Le tout-venant (« all ») garde bien tous les événements confirmés.
    assert ultimate_event_report(EVENTS, "all")["basic"]["goals"] == 6


def test_ultimate_match_report_differential_ignores_uncertain_side():
    match = SimpleNamespace(events=EVENTS)
    report = ultimate_match_report(match)
    assert report["team"]["basic"]["goals"] == 4
    assert report["opponent"]["basic"]["goals"] == 1


def test_team_performance_report_ignores_uncertain_side():
    from services.performance_intelligence import team_performance_report
    neutral_only = team_performance_report(SimpleNamespace(events=[ev(i, "goal", "neutral") for i in range(6)]))
    with_team = team_performance_report(SimpleNamespace(events=[ev(i, "goal", "for") for i in range(6)]))
    def attack(report):
        return next(d for d in report["dimensions"] if d["key"] == "Attack")
    assert attack(with_team)["score"] is not None          # 6 buts de notre équipe : dimension notée
    assert attack(neutral_only)["score"] is None           # 6 buts au camp incertain : rien n'est crédité


def test_scoring_patterns_side_events_ignore_uncertain_side():
    pytest.importorskip("sqlalchemy")
    from services.team_scoring_patterns import _side_events
    match = SimpleNamespace(events=EVENTS)
    assert sum(e.event_type == "goal" for e in _side_events(match, "for")) == 4
    assert sum(e.event_type == "goal" for e in _side_events(match, "against")) == 1
