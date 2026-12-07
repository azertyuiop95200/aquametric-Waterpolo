"""P2-183 : « Passes réussies » / « % passes réussies » de l'espace d'analyse alignés sur les autres sections."""
from types import SimpleNamespace as NS

from services.match_statistics import build_match_statistics


def ev(kind, perspective="for"):
    return NS(event_type=kind, confidence="CONFIRMED", source="manual", player_id=None, note="",
              context_meta=NS(perspective=perspective, phase_tag="auto"))


def test_pass_rate_from_coded_completions_and_failures():
    events = [ev("pass_complete")] * 4 + [ev("key_pass")] * 2 + [ev("assist")] * 2 + [ev("bad_pass")] * 2
    stats = build_match_statistics(NS(events=events, team=None))["for"]
    assert stats["passes_complete"] == 8
    assert stats["pass_completion_rate"] == 80.0       # avant : vide (aucun « pass_attempt » codé)


def test_no_rate_when_no_failed_pass_coded():
    stats = build_match_statistics(NS(events=[ev("pass_complete")] * 3, team=None))["for"]
    assert stats["passes_complete"] == 3
    assert stats.get("pass_completion_rate") is None   # pas de « 100 % » trompeur


def test_explicit_attempts_still_take_priority():
    events = [ev("pass_attempt")] * 10 + [ev("pass_complete")] * 6 + [ev("bad_pass")]
    stats = build_match_statistics(NS(events=events, team=None))["for"]
    assert stats["pass_completion_rate"] == 60.0


def test_turnovers_include_bad_passes_like_other_sections():
    """P2-184 : même total de pertes que le tableau équipe / ultimate_analytics."""
    events = [ev("turnover")] * 3 + [ev("bad_pass")] * 2 + [ev("pass_complete")] * 5
    stats = build_match_statistics(NS(events=events, team=None))["for"]
    assert stats["turnovers"] == 5
    assert stats["bad_passes"] == 2
