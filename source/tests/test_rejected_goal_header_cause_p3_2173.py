"""P3-2173 (sonde 657 : `sonde_deux_fichiers.py --duree 7:00 --sup-trou --lille-goal-unfilmed --code-lille 6:40 --feuilles
juste --tableaux mt-ecart`) : le 3ᵉ but de Granville (P2 7:55, chrono invalide pour des périodes de 7:00) est rejeté ; l'en-tête
« Score final 3 – 1 (… écart avec le score codé (2 – 1) non expliqué par les périodes non codées …) » ne citait pas ce but
rejeté, dit seulement dans le rappel du dernier import."""
from types import SimpleNamespace

import match_stats_routes as msr

MATCH = SimpleNamespace(team=SimpleNamespace(name="Granville"), opponent="Lille")
CODING = SimpleNamespace(team_a="Granville", team_b="Lille")


def test_rejected_goal_of_lacking_team_is_a_cause(monkeypatch):
    monkeypatch.setattr(msr, "_rejected_goals", lambda match, coding: {"A": 1})
    assert msr._rejected_goals_cause(MATCH, CODING, {"A"}) == (
        " ; 1 but de Granville rejeté à l'import, non compté (à recoder)")
    monkeypatch.setattr(msr, "_rejected_goals", lambda match, coding: {"A": 2, "B": 1})
    assert msr._rejected_goals_cause(MATCH, CODING, {"A", "B"}) == (
        " ; 2 buts de Granville et 1 but de Lille rejetés à l'import, non comptés (à recoder)")


def test_no_cause_for_other_team_or_without_rejection(monkeypatch):
    monkeypatch.setattr(msr, "_rejected_goals", lambda match, coding: {"B": 1})
    assert msr._rejected_goals_cause(MATCH, CODING, {"A"}) == ""  # but rejeté de l'équipe sans écart : n'explique rien
    monkeypatch.setattr(msr, "_rejected_goals", lambda match, coding: {})
    assert msr._rejected_goals_cause(MATCH, CODING, {"A"}) == ""


def test_rejected_goals_make_the_whole_gap_p2_2603(monkeypatch):
    """P2-2603 (sonde 700) : « écart … non expliqué par les périodes non codées … ; 1 but de Lille rejeté » : le but rejeté
    fait tout l'écart — dit comme tel ; écart plus grand, ou but rejeté d'une autre équipe : rien (réserve inchangée)."""
    monkeypatch.setattr(msr, "_rejected_goals", lambda match, coding: {"B": 1})
    assert msr._rejected_goals_whole_gap(MATCH, CODING, {"A": 0, "B": 1}) == (
        "1 but de Lille rejeté à l'import, non compté (à recoder) — il explique tout l'écart")
    assert msr._rejected_goals_whole_gap(MATCH, CODING, {"A": 0, "B": 2}) == ""
    assert msr._rejected_goals_whole_gap(MATCH, CODING, {"A": 1, "B": 1}) == ""
    assert msr._rejected_goals_whole_gap(MATCH, CODING, {"A": -1, "B": 1}) == ""
    monkeypatch.setattr(msr, "_rejected_goals", lambda match, coding: {"A": 2, "B": 1})
    assert msr._rejected_goals_whole_gap(MATCH, CODING, {"A": 2, "B": 1}) == (
        "2 buts de Granville et 1 but de Lille rejetés à l'import, non comptés (à recoder) — ils expliquent tout l'écart")
