"""P1-71 : un but codé en contre-attaque sur la seule ligne de tir compte comme une contre-attaque."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ev.compute(rows)


def test_counter_attack_goal_coded_on_shot_only_counts():
    S = _S('1,8:00,A,,possession,but,superiorite\n1,7:50,A,4,tir,but,superiorite\n'
           '1,7:40,B,,possession,perte,\n1,7:30,A,5,tir,but,contre_attaque\n')
    A, B = S['equipes']['A'], S['equipes']['B']
    assert (A['contre_attaques'], A['contre_attaques_buts']) == (1, 1)
    assert (A['transitions']['contre_attaques'], A['transitions']['contre_attaques_buts']) == (1, 1)
    assert (B['transitions']['contre_attaques_subies'], B['transitions']['buts_encaisses_contre_attaque']) == (1, 1)


def test_possession_and_shot_coding_the_same_counter_attack_are_not_added():
    S = _S('1,8:00,A,,possession,but,contre_attaque\n1,7:52,A,5,tir,but,contre_attaque\n'
           '1,7:40,A,,possession,perte,contre_attaque\n')
    A = S['equipes']['A']
    assert (A['contre_attaques'], A['contre_attaques_buts']) == (2, 1)
    assert A['transitions']['pct_contre_attaque'] == 50.0
