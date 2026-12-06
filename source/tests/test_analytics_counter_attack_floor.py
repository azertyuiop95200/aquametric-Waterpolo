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


def test_penalty_shot_without_coded_foul_counts_as_penalty_won_and_conceded():
    """P1-72 : un tir de penalty codé sans la ligne « penalty_concede » = au moins un penalty obtenu / concédé."""
    S = _S('1,6:00,B,9,penalty_concede,,\n1,5:59,A,4,tir,but,penalty\n2,3:00,A,5,tir,arret,penalty\n')
    A, B = S['equipes']['A'], S['equipes']['B']
    assert A['penalties_obtenus'] == 2 and B['penalties_concedes'] == 2
    assert A['penalties_concedes'] == 0 and B['penalties_obtenus'] == 0


def test_single_coordinate_is_a_row_error_not_a_report_crash():
    """P1-73 : x sans y faisait planter tout le rapport (calcul de zone) ; la ligne est maintenant refusée et dite."""
    from analytics.cli import generate_report
    text = 'periode,chrono,equipe,joueur,type,issue,situation,x,y\n1,7:00,A,4,tir,but,,5,\n1,6:00,A,5,tir,but,,5,10\n'
    rows, errors = ev.load_events(text)
    assert len(rows) == 1 and errors and 'x ET y' in errors[0]
    html, _ = generate_report(text)
    assert html


def test_goal_after_loss_coded_on_shot_line_only_counts():
    """P1-74 : but adverse codé sur la seule ligne de tir pendant la possession qui suit une perte = but encaissé
    après perte (avant : 0/1 parce que la possession adverse n'avait pas d'issue « but »)."""
    S = _S('1,8:00,A,,possession,perte,\n1,7:50,B,,possession,,\n1,7:40,B,7,tir,but,\n1,7:40,A,,possession,perte,\n'
           '1,7:30,B,,possession,,\n1,7:00,A,,possession,,\n1,6:55,B,8,tir,but,\n')
    tr = S['equipes']['A']['transitions']
    # 2 pertes suivies d'une possession adverse ; seul le but de 7:40 tombe dans la possession adverse (celui de 6:55
    # suit une possession de A, il n'est pas rattaché à la deuxième perte).
    assert (tr['buts_encaisses_apres_perte'], tr['possessions_adverses_apres_perte']) == (1, 2)


def test_goal_coded_on_both_lines_after_loss_counted_once():
    S = _S('1,8:00,A,,possession,perte,\n1,7:50,B,,possession,but,\n1,7:45,B,7,tir,but,\n1,7:45,A,,possession,,\n')
    tr = S['equipes']['A']['transitions']
    assert (tr['buts_encaisses_apres_perte'], tr['possessions_adverses_apres_perte']) == (1, 1)


def test_loss_coded_on_player_line_only_counts_for_transition():
    """P1-75 : perte codée par la seule ligne « perte » (joueuse) pendant une possession = perte pour la transition."""
    S = _S('1,8:00,A,,possession,,\n1,7:52,A,4,perte,,\n1,7:50,B,,possession,,\n1,7:45,B,7,tir,but,\n'
           '1,7:45,A,,possession,perte,\n1,7:40,A,5,perte,,\n1,7:40,B,,possession,,\n')
    tr = S['equipes']['A']['transitions']
    # Deuxième perte codée des deux façons : comptée une fois.
    assert (tr['buts_encaisses_apres_perte'], tr['possessions_adverses_apres_perte']) == (1, 2)


def test_power_play_goal_coded_on_possession_only_counts():
    """P1-76 : possession 6c5 terminée par un but, tir codé sans situation -> 1 but en supériorité (avant : 0/1)."""
    S = _S('1,8:00,B,3,exclusion,,\n1,7:58,A,,possession,but,superiorite\n1,7:50,A,4,tir,but,\n'
           '1,7:40,B,,possession,but,\n1,7:30,B,6,tir,but,\n'
           '1,7:00,A,,possession,perte,superiorite\n')
    A, B = S['equipes']['A'], S['equipes']['B']
    assert (A['sup_buts'], A['sup_occasions']) == (1, 2)
    assert (B['inf_buts_encaisses'], B['inf_occasions']) == (1, 2)
    assert A['par_periode'][1]['sup_buts'] == 1


def test_power_play_goal_coded_on_both_lines_counted_once():
    S = _S('1,7:58,A,,possession,but,superiorite\n1,7:50,A,4,tir,but,superiorite\n')
    assert S['equipes']['A']['sup_buts'] == 1 and S['equipes']['B']['inf_buts_encaisses'] == 1


def test_shot_without_situation_inherits_its_possession_situation():
    """P1-77 : tir sans situation pendant une possession 6c5 / contre-attaque de la même équipe = tir de cette situation ;
    situation saisie sur le tir jamais modifiée ; possession adverse au même instant = possession qui suit le tir."""
    rows, errors = ev.load_events(HEAD + '1,7:58,A,,possession,but,superiorite\n1,7:50,A,4,tir,but,\n'
                                  '1,7:40,B,,possession,,contre_attaque\n1,7:35,B,6,tir,arret,jeu_place\n'
                                  '1,7:30,A,,possession,,\n1,7:20,A,5,tir,hors_cadre,\n'
                                  '1,7:10,B,,possession,,inferiorite\n1,7:00,A,8,tir,arret,\n1,7:00,B,,possession,,inferiorite\n')
    assert not errors
    shots = [e for e in rows if e['type'] == 'tir']
    assert [e['situation'] for e in shots] == ['superiorite', 'jeu_place', 'jeu_place', 'jeu_place']
    assert [bool(e.get('situation_heritee')) for e in shots] == [True, False, False, False]
    S = ev.compute(rows)
    assert S['equipes']['A']['par_situation']['superiorite'] == dict(tirs=1, buts=1, pct=100.0)
    assert S['qualite']['tirs_situation_heritee'] == 1


def test_insight_does_not_count_counter_attacks_when_possessions_carry_no_situation():
    """P1-84 : buts en contre-attaque codés sur le seul tir -> la synthèse cite les buts, pas « 1 contre-attaque(s) »
    (le comparatif dit « non codé »)."""
    from analytics.events import compute, load_events
    from analytics.report import insights
    rows, err = load_events('periode,chrono,equipe,joueur,type,issue,situation\n'
                            '1,7:00,A,,possession,,\n1,6:50,A,5,tir,but,contre_attaque\n')
    assert not err
    S = compute(rows)
    assert S['contre_attaques_codees'] is False
    text = ' '.join(insights(S))
    assert '1 contre-attaque, 1 but' not in text and 'contre-attaque(s)' not in text
    assert '1 but codé en contre-attaque (nombre de contre-attaques non mesuré' in text
    rows2, _ = load_events('periode,chrono,equipe,joueur,type,issue,situation\n'
                           '1,7:00,A,,possession,but,contre_attaque\n1,6:50,A,5,tir,but,contre_attaque\n')
    assert 'Équipe A : 1 contre-attaque, 1 but.' in ' '.join(insights(compute(rows2)))


def test_counter_attack_floor_applied_per_period():
    """P1-127 : 2 contre-attaques codées en Q1 sans but, 1 but en contre-attaque codé sur le seul tir en Q2 -> 3."""
    from analytics.events import compute, load_events
    csv = ("periode,chrono,equipe,joueur,type,issue,situation\n"
           "1,7:00,A,,possession,tir_rate,contre_attaque\n"
           "1,6:00,A,,possession,perte,contre_attaque\n"
           "2,6:30,A,4,tir,but,contre_attaque\n")
    events, errors = load_events(csv)
    assert not errors
    S = compute(events)
    A = S['equipes']['A']
    assert (A['contre_attaques'], A['contre_attaques_buts']) == (3, 1)
    tr = A['transitions']
    assert (tr['contre_attaques'], tr['contre_attaques_buts']) == (3, 1)
    assert S['equipes']['B']['transitions']['contre_attaques_subies'] == 3


def test_shot_far_from_its_possession_does_not_inherit_situation():
    """P1-129 : tir sans situation > 35 s après la possession 6c5, ou après un tir adverse codé entre les deux = jeu placé."""
    rows, errors = ev.load_events(HEAD + '1,7:58,A,,possession,,superiorite\n1,7:00,A,4,tir,but,\n'
                                  '2,7:58,A,,possession,,superiorite\n2,7:50,B,6,tir,arret,\n2,7:45,A,5,tir,but,\n'
                                  '3,7:58,A,,possession,,superiorite\n3,7:30,A,7,tir,but,\n')
    assert not errors
    shots = [e for e in rows if e['type'] == 'tir' and e['equipe'] == 'A']
    assert [e['situation'] for e in shots] == ['jeu_place', 'jeu_place', 'superiorite']
    S = ev.compute(rows)
    assert S['equipes']['A']['sup_buts'] == 1
