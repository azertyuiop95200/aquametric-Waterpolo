"""P1-199 : taux de réussite en supériorité / stops en infériorité bornés à [0, 100] %.

Une séquence taguée couvre jusqu'à 35 s : deux buts de la même équipe peuvent y tomber (le 2ᵉ sans nouveau
marqueur de phase). Avant, la somme des buts était divisée par le nombre de séquences (Zone+ > 100 %, stops < 0 %).
"""
from types import SimpleNamespace

from services.tactical_engine import analyze_match_tactics


def ev(second, kind, perspective="for", phase="auto"):
    return SimpleNamespace(second=second, event_type=kind, note="", player_id=None, confidence="CONFIRMED",
                           context_meta=SimpleNamespace(perspective=perspective, phase_tag=phase, quality_tag=""))


def _headline(report, label):
    return next(h for h in report["headline"] if h["label"] == label)


def _pct(value):
    return float(value.rstrip("%"))


def test_power_play_success_counts_sequences_with_a_goal():
    events = []
    for start in (0, 100, 200):
        events += [ev(start, "power_play_start"), ev(start + 8, "goal"), ev(start + 25, "goal")]
    report = analyze_match_tactics(SimpleNamespace(events=events))
    pp = _headline(report, "Réussite en Zone+ (tags)")
    assert _pct(pp["value"]) == 100.0
    assert pp["detail"].startswith("3/3 séquences")


def test_penalty_kill_stops_never_negative():
    events = []
    for start in (0, 100):
        events += [ev(start, "penalty_kill_start"), ev(start + 5, "goal", "against"), ev(start + 20, "goal", "against")]
    events += [ev(300, "penalty_kill_start"), ev(310, "save")]
    report = analyze_match_tactics(SimpleNamespace(events=events))
    pk = _headline(report, "Stops à 5 contre 6 (tags)")
    assert 0.0 <= _pct(pk["value"]) <= 100.0
    assert _pct(pk["value"]) == round(100 / 3, 1)
    assert "2 séquences avec but encaissé sur 3" in pk["detail"]


def test_team_performance_penalty_kill_stops_are_sequences_without_goal():
    from services.performance_intelligence import team_performance_report
    events = [ev(0, "penalty_kill_start"), ev(5, "goal", "against"), ev(20, "goal", "against"),
              ev(100, "penalty_kill_start"), ev(110, "save"), ev(200, "penalty_kill_start"), ev(210, "block")]
    report = team_performance_report(SimpleNamespace(events=events))
    zone = next(d for d in report["dimensions"] if d["key"] == "Zone−")
    assert "3 séquences · 2 stops · 2 buts encaissés" in zone["evidence"]


def test_own_blocked_shots_are_not_defensive_blocks():
    """P1-200 : shot_blocked (notre tir contré) n'alimente ni les « blocs » défensifs ni les séquences productives."""
    from services.performance_intelligence import team_performance_report
    from services.tactical_engine import build_phase_sequences
    events = [ev(i * 10, "shot_blocked") for i in range(4)]
    report = team_performance_report(SimpleNamespace(events=events))
    defence = next(d for d in report["dimensions"] if d["key"] == "Defence")
    assert defence["score"] is None                       # avant : « 4 blocs » notés en défense
    seqs = build_phase_sequences([ev(0, "counterattack_start"), ev(5, "shot_blocked")])
    assert seqs[0]["blocks_for"] == 0 and seqs[0]["shots_for"] == 1


def test_defensive_blocks_are_not_shots():
    """P1-202 : un contre défensif (« block ») n'est ni un tir de l'équipe ni un tir adverse."""
    events = [ev(10, "goal"), ev(60, "goal"), ev(100, "block"), ev(150, "block"), ev(200, "block"),
              ev(250, "block", "against"), ev(300, "shot_off_target", "against")]
    report = analyze_match_tactics(SimpleNamespace(events=events))
    shot = _headline(report, "Réussite au tir (tags)")
    assert shot["value"] == "100.0%" and "2 tirs tagués" in shot["detail"]
    assert _headline(report, "Réussite adverse (tags)")["value"] == "0.0%"
