"""P1-318 : un codage d'une seule équipe (aucune action adverse, moins de ONE_TEAM_MIN_EVENTS actions) affichait un score
adverse « 0 » compté comme une victoire dans le bilan de l'équipe. Il est maintenant hors bilan, dénombré à part."""
from types import SimpleNamespace


def test_coding_summary_reports_silent_team():
    from analytics.app_bridge import coding_summary
    csv = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n2,6:00,A,3,tir,arret\n"
           "3,6:00,A,3,tir,arret\n4,6:00,A,3,tir,arret\n")
    s = coding_summary(csv)
    assert s["silent_teams"] == ["B"]
    assert s["missing_periods"] == []
    both = coding_summary(csv + "4,5:00,B,4,tir,arret\n")
    assert both["silent_teams"] == []


def test_team_record_excludes_one_team_coding():
    from main import _team_record
    team = SimpleNamespace(name="Lyon")
    ms = [SimpleNamespace(id=1), SimpleNamespace(id=2)]
    scores = {1: {"a": "3", "b": "0", "name_a": "Lyon", "name_b": "Nice", "silent_teams": ["B"]},
              2: {"a": "2", "b": "4", "name_a": "Lyon", "name_b": "Sète", "silent_teams": []}}
    rec = _team_record(team, ms, scores)
    assert rec["played"] == 1 and rec["won"] == 0 and rec["lost"] == 1 and rec["one_team"] == 1
    assert (rec["gf"], rec["ga"]) == (2, 4)
