"""P1-284 : un tir codé « inferiorite » (l'équipe attaque à 5 contre 6) atteste une supériorité ADVERSE, donc une
exclusion de l'équipe. Avant, « supériorité 0/0 » (adversaire) et « infériorité défendue 0/0 » s'affichaient à côté de
« Infériorité (5c6) 1/1 » dans le tableau par situation, sans alerte."""
import re

from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
BODY = ("1,7:00,A,4,tir,but,inferiorite\n"
        "1,6:00,B,5,tir,but,jeu_place\n"
        "1,5:00,A,4,tir,arret,jeu_place\n")


def _S(body):
    rows, err = load_events(HEAD + body)
    assert not err, err
    return compute(rows)


def test_shorthanded_shot_floors_opponent_powerplay():
    S = _S(BODY)
    A, B = S['equipes']['A'], S['equipes']['B']
    assert B['sup_occasions'] == 1 and B['sup_buts'] == 0 and B['sup_occasions_plancher'] and B['sup_pct'] is None
    assert A['inf_occasions'] == 1 and A['inf_occasions_plancher']
    assert A['sup_occasions'] == 0


def test_report_and_consistency():
    html, err = generate_report(HEAD + BODY, team_names=('Nice', 'Lille'))
    assert not err
    t = ' '.join(re.sub(r'<[^>]+>', ' ', html).split())
    assert 'Lille — supériorité 0/≥1' in t and 'Lille — supériorité 0/0' not in t
    assert '1 supériorité attestée par des tirs de Nice codés « inferiorite »' in t


def test_coded_exclusion_no_floor():
    S = _S("1,7:20,A,3,exclusion,,\n" + BODY)
    B = S['equipes']['B']
    assert B['sup_occasions'] == 1 and not B['sup_occasions_plancher'] and B['sup_pct'] == 0
