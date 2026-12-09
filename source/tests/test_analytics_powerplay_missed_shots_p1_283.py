"""P1-283 : un tir raté / arrêté codé « superiorite » suppose une supériorité (donc une exclusion adverse). Avant, seuls
les BUTS en supériorité relevaient le nombre d'occasions : « supériorité 0/0 » s'affichait à côté de « Supériorité
(6c5) 0/1 » dans le tableau par situation, sans aucune alerte de cohérence."""
import re

from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
NO_FOUL = ("1,7:00,A,4,tir,arret,superiorite\n"
           "1,6:00,B,5,tir,but,jeu_place\n"
           "1,5:00,A,4,tir,but,jeu_place\n")
ONE_FOUL_REBOUND = ("1,7:20,B,3,exclusion,,\n"
                    "1,7:10,A,4,tir,arret,superiorite\n"
                    "1,7:05,A,6,tir,poteau,superiorite\n"   # rebond : même supériorité
                    "1,6:00,B,5,tir,but,jeu_place\n")
TWO_ATTACKS = ONE_FOUL_REBOUND + "1,5:00,A,4,tir,arret,superiorite\n"


def _S(body):
    rows, err = load_events(HEAD + body)
    assert not err, err
    return compute(rows)


def _text(body):
    html, err = generate_report(HEAD + body, team_names=('Nice', 'Lille'))
    assert not err
    return ' '.join(re.sub(r'<[^>]+>', ' ', html).split())


def test_missed_powerplay_shot_without_foul_is_a_floor():
    A, B = _S(NO_FOUL)['equipes']['A'], _S(NO_FOUL)['equipes']['B']
    assert A['sup_occasions'] == 1 and A['sup_buts'] == 0
    assert A['sup_occasions_plancher'] and A['sup_pct'] is None
    assert B['inf_occasions'] == 1 and B['inf_occasions_plancher']
    t = _text(NO_FOUL)
    assert 'Nice — supériorité 0/≥1' in t and 'Nice — supériorité 0/0' not in t
    assert '1 attaque en supériorité (tirs codés « superiorite », 0 but) pour 0 supériorité codée' in t


def test_rebound_in_same_powerplay_counts_once():
    A = _S(ONE_FOUL_REBOUND)['equipes']['A']
    assert A['sup_occasions'] == 1 and not A['sup_occasions_plancher']
    assert A['sup_pct'] == 0
    assert 'exclusions probablement non codées' not in _text(ONE_FOUL_REBOUND)


def test_two_attacks_for_one_foul_flagged():
    A = _S(TWO_ATTACKS)['equipes']['A']
    assert A['sup_occasions'] == 2 and A['sup_occasions_plancher']
    assert '2 attaques en supériorité' in _text(TWO_ATTACKS)


def test_coverage_wording_mentions_shots():
    t = _text(NO_FOUL)
    assert 'des buts ou tirs codés « superiorite » dépassent les exclusions codées' in t
