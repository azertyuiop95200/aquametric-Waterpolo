"""P1-297 : « perd le ballon sur 100 % de ses possessions » alors que la seule possession codée finit par un but."""
from analytics.events import compute, load_events
from analytics.report import insights

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _S(csv):
    rows, _ = load_events(HEAD + csv)
    return compute(rows)


def test_loss_after_a_scoring_possession_is_not_a_100_percent_loss_rate():
    S = _S("1,7:30,A,5,possession,but,\n1,7:20,A,5,tir,but,\n1,4:00,A,2,perte,,\n1,3:00,B,4,tir,arret,\n")
    A = S['equipes']['A']
    assert A['pct_pertes'] is None and A['pertes_possessions_incoherent'] == (1, 0)
    text = " ".join(insights(S))
    assert "perd le ballon sur 100" not in text
    assert "possessions incomplètement codées, % de pertes non mesuré" in text


def test_coherent_losses_still_reported():
    S = _S("1,7:30,A,5,possession,but,\n1,7:20,A,5,tir,but,\n1,5:00,A,2,possession,perte,\n1,4:50,A,2,perte,,\n"
           "1,3:00,B,4,tir,arret,\n")
    A = S['equipes']['A']
    assert A['pct_pertes'] == 50 and A['pertes_possessions_incoherent'] is None
    assert "perd le ballon sur 50" in " ".join(insights(S))


def test_possessions_without_issue_can_hold_the_losses():
    S = _S("1,7:30,A,5,possession,,\n1,7:00,A,2,perte,,\n1,6:00,B,4,tir,arret,\n")
    assert S['equipes']['A']['pct_pertes'] == 100
