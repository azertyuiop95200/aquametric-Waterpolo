"""P2-33 : déroulé du score (en tête, égalisations, plus grand écart, temps passé en tête) calculé sur le codage."""
from analytics import events as ev
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ev.compute(rows)


def test_lead_changes_ties_and_time_in_lead():
    d = _S('1,7:00,A,4,tir,but\n1,5:00,B,7,tir,but\n2,6:00,B,7,tir,but\n')['deroule_score']
    assert d['changements_en_tete'] == 1 and d['egalisations'] == 1
    assert d['ecart_max'] == {'A': 1, 'B': 1}
    t = d['temps']
    assert (t['egalite'], t['A'], t['B'], t['total']) == (480.0, 120.0, 360.0, 960.0)


def test_no_goal_means_nothing_to_show():
    assert _S('1,7:00,A,4,tir,arret\n')['deroule_score'] is None
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,arret\n')
    assert 'id="derouleScore"' not in html


def test_report_shows_flow_and_largest_lead():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n1,6:00,A,5,tir,but\n1,5:00,A,4,tir,but\n2,4:00,B,7,tir,but\n')
    assert 'id="derouleScore"' in html and '0 changement d\'équipe en tête' in html and '+3 pour' in html
    assert 'égalité 1:00' in html


def test_shootout_goals_do_not_change_the_flow():
    rows, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,4,tir,but,\n'
                                  '5,0:00,B,7,tir,but,tirs_au_but\n5,0:00,B,8,tir,but,tirs_au_but\n')
    assert not errors, errors
    d = ev.compute(rows)['deroule_score']
    assert d['ecart_max'] == {'A': 1, 'B': 0} and d['changements_en_tete'] == 0


def test_last_minute_goals_per_period():
    d = _S('1,0:40,A,4,tir,but\n1,1:00,B,7,tir,but\n2,1:01,B,7,tir,but\n2,0:05,A,4,tir,but\n')['deroule_score']
    assert d['derniere_minute'] == {'A': 2, 'B': 1}


def test_after_timeouts_counts_first_shot_of_requesting_team():
    S = _S('1,5:00,A,,temps_mort,\n1,4:40,B,7,tir,arret\n1,4:35,A,4,tir,but\n1,4:30,A,4,tir,but\n'
           '2,6:00,B,,temps_mort,\n2,5:00,B,7,tir,but\n')
    assert S['apres_temps_mort'] == {'A': {'temps_morts': 1, 'suivis_tir': 1, 'suivis_but': 1, 'sans_tir_fin_periode': 0},
                                     'B': {'temps_morts': 1, 'suivis_tir': 0, 'suivis_but': 0, 'sans_tir_fin_periode': 0}}
    html, _ = generate_report(HEAD + '1,5:00,A,,temps_mort,\n1,4:35,A,4,tir,arret\n')
    assert 'id="apresTempsMort"' in html and "d'un but : 0" in html


def test_no_timeout_coded_is_not_zero():
    assert _S('1,7:00,A,4,tir,but\n')['apres_temps_mort'] is None
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n')
    assert 'id="apresTempsMort"' not in html


def test_scoring_runs_and_longest_drought():
    # P2-41 : A marque 3 fois d'affilée, B une fois ; périodes de 8 min (bornes réglées 0-960 s sur 2 périodes).
    d = _S('1,7:00,A,4,tir,but\n1,6:00,A,5,tir,but\n1,5:00,B,7,tir,but\n2,6:00,A,4,tir,but\n2,5:00,A,4,tir,but\n')['deroule_score']
    assert d['serie_max'] == {'A': 2, 'B': 1}
    dr = d['disette_max']
    # A : buts à 60, 120, 600, 660 s -> plus long écart 120→600 = 480 s ; B : but à 180 s -> 180→960 = 780 s.
    assert dr == {'A': 480.0, 'B': 780.0}
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n1,6:00,A,5,tir,but\n1,5:00,B,7,tir,but\n')
    assert 'plus longue série de buts sans réponse' in html and 'plus longue période sans marquer' in html


def test_shot_after_opponent_possession_does_not_follow_timeout():
    """P1-79 : A perd le ballon après son temps mort (possession B codée), puis tire 20 s plus tard : le tir ne suit
    pas le temps mort. Sans possession adverse entre les deux, il le suit toujours."""
    S = _S('1,5:00,A,,temps_mort,\n1,4:58,A,,possession,perte\n1,4:50,B,,possession,\n1,4:45,B,7,tir,arret\n'
           '1,4:40,A,,possession,\n1,4:30,A,4,tir,but\n'
           '2,6:00,A,,temps_mort,\n2,5:58,A,,possession,\n2,5:40,A,5,tir,but\n2,5:40,B,,possession,\n')
    assert S['apres_temps_mort']['A'] == {'temps_morts': 2, 'suivis_tir': 1, 'suivis_but': 1, 'sans_tir_fin_periode': 0}


def test_uncoded_period_before_last_coded_one_is_not_time_in_lead():
    """P1-131 : P2 non codée entre P1 et P3 = score inconnu pendant 8 min : ni « en tête », ni « 31:00 sans marquer »."""
    body = '1,7:00,A,4,tir,but\n3,6:00,B,7,tir,but\n4,5:00,B,7,tir,but\n'
    d = _S(body)['deroule_score']
    assert d['periodes_manquantes'] == [2]
    assert d['temps'] is None and d['disette_max'] is None
    assert d['changements_en_tete'] == 1  # compté sur les buts codés, signalé comme partiel
    html, _ = generate_report(HEAD + body)
    assert 'P2 non codée(s)' in html and 'sur 32:00 de périodes codées' not in html and '31:00' not in html


def test_missing_first_period_and_trailing_periods():
    assert _S('2,7:00,A,4,tir,but\n')['deroule_score']['temps'] is None
    # Codage arrêté après P2 (P3/P4 absentes à la fin) : temps mesuré sur P1-P2, rien d'inventé après.
    d = _S('1,7:00,A,4,tir,but\n2,6:00,B,7,tir,but\n')['deroule_score']
    assert d['periodes_manquantes'] == [] and d['temps']['total'] == 960.0


def test_possession_without_issue_is_labelled_not_blank():
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,,possession,\n1,6:40,A,4,tir,but\n')
    assert 'Issue non codée' in html and '<tr><td></td>' not in html


def test_insights_say_coded_periods_when_some_are_missing():
    """P1-132 : P2 non codée -> pas de « marque autant dans chaque période » ni de série présentée comme complète."""
    body = ('1,7:00,A,5,tir,but\n3,6:00,A,4,tir,but\n4,5:00,A,4,tir,but\n'
            '1,5:00,B,4,tir,but\n3,5:00,B,4,tir,arret\n4,5:00,B,4,tir,but\n')
    html, _ = generate_report(HEAD + body)
    assert 'marque autant dans chaque période codée' in html and 'marque autant dans chaque période (' not in html
    assert '(périodes codées seulement)' in html
    full, _ = generate_report(HEAD + '1,7:00,A,5,tir,but\n2,6:00,A,4,tir,but\n3,5:00,A,4,tir,but\n4,5:00,A,4,tir,but\n')
    assert 'marque autant dans chaque période (1 but)' in full and 'périodes codées seulement' not in full


def test_score_chart_marks_uncoded_period():
    """P1-133 : la courbe du score montre la P2 non codée au lieu d'une période sans but."""
    from analytics.report import score_timeline_svg
    svg = score_timeline_svg(_S('1,7:00,A,4,tir,but\n3,6:00,B,7,tir,but\n'))
    assert 'class="nonCodee"' in svg and 'P2 non codée' in svg
    assert 'nonCodee' not in score_timeline_svg(_S('1,7:00,A,4,tir,but\n2,6:00,B,7,tir,but\n'))


def test_score_and_period_tables_show_uncoded_period():
    """P1-134 : tableau des buts par période et « Dynamique par période » : P2 non codée affichée « – », dans l'ordre."""
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n3,6:00,B,7,tir,but\n')
    assert '<th title="Période non codée">P2 (non codée)</th>' in html
    assert html.index('<td>P1</td>') < html.index('<td>P2</td><td colspan="9">non codée') < html.index('<td>P3</td>')
    full, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n2,6:00,B,7,tir,but\n')
    assert '(non codée)' not in full and 'colspan="9">non codée' not in full


def test_playing_time_not_measured_across_uncoded_period():
    """P1-135 : entrée en P1, P2 non codée -> ni « 24 min jouées » ni +/- qui ignore les buts de la P2."""
    body = '1,8:00,A,4,entree,\n1,7:00,A,4,tir,but\n3,6:00,B,7,tir,but\n'
    S = _S(body)
    assert S['temps_de_jeu_lacune'] == [2]
    assert S['joueuses'][('A', '4')]['minutes'] is None and S['joueuses'][('A', '4')]['plus_moins'] is None
    html, _ = generate_report(HEAD + body)
    assert 'id="tempsDeJeuLacune"' in html and 'P2 non codée(s)' in html
    ok = _S('1,8:00,A,4,entree,\n1,7:00,A,4,tir,but\n2,6:00,B,7,tir,but\n')
    assert ok['temps_de_jeu_lacune'] == [] and ok['joueuses'][('A', '4')]['minutes'] == 16.0


def test_team_never_ahead_is_said_not_plus_zero():
    """« +0 pour B » remplacé par « B jamais en tête »."""
    from analytics.cli import generate_report
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,4,tir,but,\n1,6:00,B,5,tir,but,\n')
    assert 'plus grand écart : +1 pour Équipe A, Équipe B jamais en tête' in html and '+0 pour' not in html


def test_timeout_near_end_of_period_without_shot_flagged_p2_128():
    """P2-128 : temps mort à 0:20 sans tir -> fenêtre incomplète signalée ; à 5:00 sans tir -> non signalé."""
    S = _S('1,0:20,A,,temps_mort,\n2,5:00,A,,temps_mort,\n2,4:00,B,7,tir,but\n')
    assert S['apres_temps_mort']['A']['sans_tir_fin_periode'] == 1
    html, _ = generate_report(HEAD + '1,0:20,A,,temps_mort,\n2,4:00,B,7,tir,but\n')
    assert "dont 1 sans tir à moins de 35 s de la fin d'une période : fenêtre incomplète" in html
