"""P1-203 : % d'arrêts et buts encaissés tiennent compte des buts codés de l'adversaire."""
from types import SimpleNamespace as NS

from services.match_statistics import build_match_statistics


def ev(kind, perspective="for"):
    return NS(event_type=kind, confidence="CONFIRMED", source="manual", player_id=None, note="",
              context_meta=NS(perspective=perspective, phase_tag="auto"))


def test_save_efficiency_uses_opponent_goals():
    events = [ev("save")] * 5 + [ev("goal", "against")] * 10 + [ev("goal")] * 3 + [ev("save", "against")] * 1
    stats = build_match_statistics(NS(events=events, team=None))
    assert stats["for"]["goals_against"] == 10
    assert stats["for"]["shots_on_goal_received"] == 15
    assert stats["for"]["save_efficiency"] == 33.3          # avant : 100.0 (5 / (5 + 0))
    assert stats["against"]["goals_against"] == 3
    assert stats["against"]["save_efficiency"] == 25.0


def test_explicit_goal_against_is_not_double_counted():
    events = [ev("save")] * 2 + [ev("goal_against")] * 2 + [ev("goal", "against")] * 2
    stats = build_match_statistics(NS(events=events, team=None))
    assert stats["for"]["goals_against"] == 2
    assert stats["for"]["save_efficiency"] == 50.0


def test_no_save_rate_when_saves_were_not_tracked():
    events = [ev("shot_off_target")] + [ev("goal", "against")] * 4
    stats = build_match_statistics(NS(events=events, team=None))
    assert stats["for"]["goals_against"] == 4
    assert "save_efficiency" not in stats["for"]


def test_generic_exclusion_counts_as_committed():
    stats = build_match_statistics(NS(events=[ev("exclusion"), ev("exclusion_committed")], team=None))
    assert stats["for"]["exclusions_committed"] == 2


def tev(second, kind, perspective="for"):
    e = ev(kind, perspective)
    e.second = second
    return e


def test_power_play_and_penalty_kill_rates_derived_from_coded_starts():
    """P1-204 : % supériorité / % stops 5v6 déduits des démarrages codés (avant : toujours 0 %)."""
    events = [tev(0, "power_play_start"), tev(9, "goal"), tev(100, "power_play_start"), tev(110, "shot_off_target"),
              tev(200, "power_play_start"), tev(260, "goal"),
              tev(300, "penalty_kill_start"), tev(310, "goal", "against"), tev(400, "penalty_kill_start"),
              tev(405, "save")]
    stats = build_match_statistics(NS(events=events, team=None))["for"]
    assert stats["power_play_starts"] == 3
    assert stats["power_play_goals"] == 1 and stats["power_play_conversion"] == 33.3
    assert stats["power_play_shots"] == 2
    assert stats["penalty_kill_starts"] == 2
    assert stats["penalty_kill_stops"] == 1 and stats["penalty_kill_stop_rate"] == 50.0
