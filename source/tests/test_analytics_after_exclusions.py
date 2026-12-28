"""P2-43 : suite des exclusions — but marqué / encaissé dans les 20 s de jeu suivantes."""
from analytics.cli import generate_report
from analytics.events import after_exclusions, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _ev(body):
    rows, err = load_events(HEAD + body)
    assert not err
    return rows


def test_none_without_exclusion():
    assert after_exclusions(_ev('1,7:00,A,4,tir,but,\n')) is None


def test_goal_within_20s_counts_for_beneficiary():
    # B commet l'exclusion -> A en bénéficie ; but de A 15 s après (même sans situation codée).
    d = after_exclusions(_ev('1,6:00,B,3,exclusion,,\n1,5:45,A,4,tir,but,\n'))
    assert d['A'] == {'exclusions': 1, 'suivies_but': 1, 'suivies_but_encaisse': 0, 'fenetre_incomplete': 0}
    assert d['B']['exclusions'] == 0


def test_goal_after_window_or_other_period_or_penalty_not_counted():
    # P1-1564 : but de P2 40 s de jeu après l'exclusion de P1 0:10 (avant : P2 7:55, désormais dans la fenêtre, voir ci-dessous).
    d = after_exclusions(_ev('1,6:00,B,3,exclusion,,\n1,5:30,A,4,tir,but,\n'
                             '1,0:10,B,3,exclusion,,\n2,7:30,A,4,tir,but,\n'
                             '2,5:00,B,2,exclusion,,\n2,4:55,A,7,tir,but,penalty\n'
                             '3,0:10,B,3,exclusion,,\n5,1:55,A,4,tir,but,\n'))
    assert d['A'] == {'exclusions': 4, 'suivies_but': 0, 'suivies_but_encaisse': 0, 'fenetre_incomplete': 1}


def test_exclusion_continues_after_the_break_p1_1564():
    """P1-1564 : l'exclusion en cours à la fin d'une période continue à la suivante (World Aquatics, art. 2.3.8.1) : but de P2 7:55,
    15 s de jeu après l'exclusion de P1 0:10 = suite de l'exclusion (avant : « 0 suivie d'un but » et « fenêtre incomplète »)."""
    d = after_exclusions(_ev('1,0:10,B,3,exclusion,,\n2,7:55,A,4,tir,but,\n'))
    assert d['A'] == {'exclusions': 1, 'suivies_but': 1, 'suivies_but_encaisse': 0, 'fenetre_incomplete': 0}
    d = after_exclusions(_ev('1,0:10,B,3,exclusion,,\n2,7:55,B,4,tir,but,\n'))
    assert d['A'] == {'exclusions': 1, 'suivies_but': 0, 'suivies_but_encaisse': 1, 'fenetre_incomplete': 0}
    # période suivante codée, sans but dans la fenêtre : fenêtre entière (pas « incomplète ») ; fin du match (P4) : incomplète
    d = after_exclusions(_ev('1,0:10,B,3,exclusion,,\n2,6:00,A,4,tir,but,\n4,0:05,B,3,exclusion,,\n'))
    assert d['A'] == {'exclusions': 2, 'suivies_but': 0, 'suivies_but_encaisse': 0, 'fenetre_incomplete': 1}
    html, _ = generate_report(HEAD + '1,0:10,B,3,exclusion,,\n2,7:55,A,4,tir,but,\n')
    assert 'class="sub supFinPeriode"' not in html and 'écourtée' not in html
    assert "suivie d'un but marqué dans les 20 s : 1 (100 %)" in html and 'sans période suivante codée : fenêtre' not in html
    assert '<td>oui</td>' in html and '<td>non (fin de période)</td>' not in html  # tableau des exclusions
    assert 'id="butsSurnombreNonCodes"' in html  # but possiblement à 6 c 5 : buts en supériorité non mesurés, pas « 0 % »
    html, _ = generate_report(HEAD + '1,0:10,B,3,exclusion,,\n2,6:00,A,4,tir,but,\n')
    assert '<td>non</td>' in html and '<td>non (fin de période)</td>' not in html


def test_goal_conceded_by_beneficiary():
    d = after_exclusions(_ev('1,6:00,B,3,exclusion,,\n1,5:50,B,9,tir,but,\n1,5:45,A,4,tir,but,\n'))
    assert d['A'] == {'exclusions': 1, 'suivies_but': 0, 'suivies_but_encaisse': 1, 'fenetre_incomplete': 0}


def test_report_paragraph():
    html, _ = generate_report(HEAD + '1,6:00,B,3,exclusion,,\n1,5:45,A,4,tir,but,\n')
    assert 'id="apresExclusion"' in html and "1 exclusion adverse, suivie d'un but marqué dans les 20 s : 1 (100 %)" in html
    html2, _ = generate_report(HEAD + '1,7:00,A,4,tir,but,\n')
    assert 'id="apresExclusion"' not in html2


def test_key_points_line():
    html, _ = generate_report(HEAD + '1,6:00,B,3,exclusion,,\n1,5:45,A,4,tir,but,\n')
    assert "Exclusions adverses suivies d'un but dans les 20 s (hors penalty) : Équipe A 1/1." in html


def test_foul_list_ignores_penalty_goal_after_exclusion_like_summary():
    """P1-136 : exclusion puis penalty adverse marqué 10 s après : la liste ne dit plus « oui » quand le résumé dit 0/1."""
    from analytics.events import compute, load_events
    rows, err = load_events('periode,chrono,equipe,joueur,type,issue,situation\n'
                            '1,7:00,A,5,exclusion,,\n1,6:55,A,6,penalty_concede,,\n1,6:50,B,4,tir,but,penalty\n')
    assert not err
    S = compute(rows)
    excl, pen = S['fautes_graves']
    assert excl['type'] == 'exclusion' and excl['but_adverse_20s'] is False
    assert pen['type'] == 'penalty_concede' and pen['but_adverse_20s'] is True
    assert S['apres_exclusion']['B']['suivies_but'] == 0


def test_exclusion_in_last_20s_of_period_flagged_incomplete_p2_127():
    """P2-127 : exclusion à 0:10 de la fin -> fenêtre de 20 s tronquée, signalée dans le rapport."""
    d = after_exclusions(_ev('1,0:10,B,3,exclusion,,\n1,0:20,B,3,exclusion,,\n'))
    assert d['A']['exclusions'] == 2 and d['A']['fenetre_incomplete'] == 1
    # P1-1564 : exclusion en fin de P4 (fin du match) ; avant, P1 0:10 suivie d'actions de P2 (désormais : fenêtre entière)
    html, _ = generate_report(HEAD + '4,6:00,A,4,tir,but,\n4,0:10,B,3,exclusion,,\n')
    assert "dont 1 à moins de 20 s de la fin d'une période sans période suivante codée : fenêtre incomplète" in html
    assert 'dont 1 en fin de période, fenêtre incomplète' in html


def test_exclusion_balance_says_up_to_20s_p3_15():
    """P3-15 : une exclusion ne dure pas toujours 20 s (but, récupération) : « jusqu'à 20 s »."""
    html, _ = generate_report(HEAD + '1,6:00,B,3,exclusion,,\n1,5:00,A,4,tir,arret,\n')
    assert "offre jusqu'à 20 s de jeu à 6 contre 5" in html and 'offre 20 s' not in html


def test_fouls_table_flags_end_of_period_window_p2_127():
    # P1-1564 : en P4 (fin du match) ; en P1 suivie d'une P2 codée, la fenêtre continue après la pause (test P1-1564)
    html, _ = generate_report(HEAD + '4,0:10,B,3,exclusion,,\n4,5:00,B,4,exclusion,,\n4,6:00,A,4,tir,but,\n')
    assert '<td>non (fin de période)</td>' in html and '<td>non</td>' in html
    assert "durée maximale d'une exclusion" in html


def test_superiority_occasions_at_end_of_period_counted_and_flagged():
    """Lacune passage 71 : une exclusion adverse à < 20 s de la fin reste une occasion de supériorité (convention des
    feuilles officielles) mais est dénombrée et signalée sous les tuiles de supériorité."""
    from analytics.events import compute
    S = compute(_ev('1,0:10,B,3,exclusion,,\n1,5:00,B,4,exclusion,,\n1,4:50,A,4,tir,but,superiorite\n'))
    A = S['equipes']['A'] if 'equipes' in S else S['A']
    assert A['sup_occasions'] == 2 and A['sup_occasions_fin_periode'] == 1
    html, _ = generate_report(HEAD + '1,0:10,B,3,exclusion,,\n1,5:00,B,4,exclusion,,\n1,4:50,A,4,tir,but,superiorite\n')
    assert 'class="sub supFinPeriode"' in html and 'dont 1 occasion de supériorité' in html


def test_superiority_end_of_period_not_flagged_when_period_uses_coded_possessions():
    from analytics.events import compute
    S = compute(_ev('1,0:10,B,3,exclusion,,\n1,0:09,A,4,possession,tir_rate,superiorite\n'))
    A = S['equipes']['A'] if 'equipes' in S else S['A']
    assert A['sup_occasions_fin_periode'] == 0
    html, _ = generate_report(HEAD + '1,6:00,B,3,exclusion,,\n2,6:00,A,4,tir,but,\n')
    assert 'supFinPeriode' not in html


def test_inferiority_at_end_of_period_flagged_as_defended_by_default():
    from analytics.events import compute
    body = '1,0:10,A,3,exclusion,,\n1,5:00,A,4,exclusion,,\n1,4:50,B,4,tir,but,superiorite\n'
    S = compute(_ev(body))
    A = S['equipes']['A'] if 'equipes' in S else S['A']
    assert A['inf_occasions'] == 2 and A['inf_occasions_fin_periode'] == 1
    html, _ = generate_report(HEAD + body)
    assert 'class="sub infFinPeriode"' in html and 'dont 1 infériorité sur exclusion' in html and 'elle compte comme défendue' in html
