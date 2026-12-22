"""P1-1020 : un tir de rebond dans la même attaque à 6 contre 5 n'est pas une 2e attaque parce que la possession adverse
suivante est codée à la même seconde que lui."""
from analytics import advanced
from analytics.events import compute, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _events(body):
    ev, err = load_events(HEAD + body)
    assert not err
    return ev


REBOUND = (
    '1,7:00,A,,possession,tir_rate,jeu_place\n'
    '1,6:45,B,5,exclusion,,\n'
    '1,6:45,A,,possession,but,superiorite\n'
    '1,6:38,A,7,tir,arret,superiorite\n'      # arrêté, rebond gardé
    '1,6:36,A,9,tir,but,superiorite\n'        # but dans la MÊME supériorité
    '1,6:36,B,,possession,perte,jeu_place\n'  # remise en jeu codée à la même seconde
    '1,6:20,B,4,perte,,\n'
)


def test_rebound_with_same_instant_opponent_possession_is_one_attack():
    ev = _events(REBOUND)
    assert len(advanced.situation_attempts(ev, 'A', 'superiorite')) == 1
    E = compute(ev)['equipes']['A']
    assert (E['sup_occasions'], E['sup_buts']) == (1, 1)
    assert not E['sup_occasions_plancher']
    assert compute(ev)['equipes']['B']['inf_occasions'] == 1
    pp = E['par_periode'][1]
    assert (pp['sup_occasions'], pp['sup_buts']) == (1, 1)


def test_opponent_possession_before_the_second_shot_still_separates_attacks():
    # possession adverse codée AVANT le 2e tir : le ballon a changé de mains, deux attaques distinctes
    ev = _events(
        '1,6:45,B,5,exclusion,,\n'
        '1,6:38,A,7,tir,arret,superiorite\n'
        '1,6:37,B,,possession,perte,jeu_place\n'
        '1,6:30,B,6,exclusion,,\n'
        '1,6:30,A,9,tir,but,superiorite\n'
    )
    assert len(advanced.situation_attempts(ev, 'A', 'superiorite')) == 2


def test_other_opponent_line_at_same_instant_still_separates():
    # une ligne adverse autre qu'une possession (tir adverse) entre les deux : jamais regroupés
    ev = _events(
        '1,6:45,B,5,exclusion,,\n'
        '1,6:38,A,7,tir,arret,superiorite\n'
        '1,6:36,B,3,tir,arret,jeu_place\n'
        '1,6:36,A,9,tir,but,superiorite\n'
    )
    assert len(advanced.situation_attempts(ev, 'A', 'superiorite')) == 2
