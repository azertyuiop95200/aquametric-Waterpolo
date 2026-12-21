"""P2-182 : habitudes de marque — phase non renseignée exclue, taux 6v5 = démarrages suivis d'un but."""
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("sqlalchemy")

from services.team_scoring_patterns import _converted_starts, _current_side_report  # noqa: E402

_ids = iter(range(1, 10_000))


def ev(second, kind, phase="auto", perspective="for"):
    return NS(id=next(_ids), second=second, event_type=kind, confidence="CONFIRMED", note="", source="manual",
              player=None, player_id=None,
              context_meta=NS(perspective=perspective, phase_tag=phase, quality_tag=""))


def _match(events):
    return NS(id=1, events=events, media_artifacts=[], video_url="")


def test_untagged_phase_is_never_the_dominant_scoring_route():
    events = [ev(10, "goal"), ev(50, "goal"), ev(90, "goal"), ev(130, "goal", "counterattack"), ev(170, "goal", "counterattack")]
    report = _current_side_report(_match(events), "for", "Nous", [])
    dominant = [h for h in report["tendencies"] if h["title"] == "Voie de but dominante"]
    assert dominant and "Contre-attaque" in dominant[0]["text"]
    assert all("non renseignée" not in h["text"] for h in report["tendencies"])


def test_losses_concentration_ignores_untagged_phase():
    events = [ev(i * 20, "turnover") for i in range(4)]
    report = _current_side_report(_match(events), "for", "Nous", [])
    assert not [h for h in report["negative_habits"] if h["title"] == "Pertes concentrées dans une phase"]


def test_power_play_rate_counts_starts_followed_by_a_goal():
    events = [ev(0, "power_play_start"), ev(8, "goal", "power_play"), ev(20, "goal", "power_play"),
              ev(100, "power_play_start"), ev(200, "power_play_start"), ev(300, "power_play_start"),
              ev(500, "power_play_start"), ev(400, "goal", "power_play")]
    assert _converted_starts(events, "power_play_start") == 1
    report = _current_side_report(_match(events), "for", "Nous", [])
    pp = [h for h in report["positive_habits"] + report["negative_habits"] if "6v5" in h["title"]]
    # avant : 3 buts tagués 6v5 / 5 démarrages = « 6v5 productif » à 60 %
    assert pp and pp[0]["title"] == "6v5 peu productif" and pp[0]["evidence"] == "1/5"
