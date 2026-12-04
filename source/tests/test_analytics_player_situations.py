"""P2-35 : tirs par joueuse et par situation (buts/tirs, cadrés) dans le rapport statistique."""
from analytics import events as ev
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
BODY = ('1,7:00,A,4,tir,but,superiorite\n1,6:00,A,4,tir,arret,superiorite\n1,5:00,A,4,tir,hors_cadre,\n'
        '2,6:00,A,9,tir,but,contre_attaque\n2,5:00,B,7,tir,but,penalty\n2,4:00,B,,tir,but,jeu_place\n'
        '5,0:00,B,7,tir,but,tirs_au_but\n')


def test_counts_by_player_and_situation():
    rows, errors = ev.load_events(HEAD + BODY)
    assert not errors, errors
    d = ev.compute(rows)['tirs_joueuse_situation']
    assert d[('A', '4')]['superiorite'] == dict(tirs=2, buts=1, cadres=2)
    assert d[('A', '4')]['jeu_place'] == dict(tirs=1, buts=0, cadres=0)  # situation vide = jeu placé
    assert d[('B', '7')] == {'penalty': dict(tirs=1, buts=1, cadres=1)}  # tirs au but exclus
    assert ('B', '') not in d  # tireuse non codée : non attribuée


def test_report_table_only_lists_coded_situations():
    html, _ = generate_report(HEAD + BODY)
    assert 'id="tirsJoueuseSituation"' in html
    part = html.split('id="tirsJoueuseSituation"')[1].split('</table>')[0]
    assert 'Supériorité (6c5)' in part and 'Contre-attaque' in part and 'Penalty' in part
    assert 'Centre (2 m)' not in part and 'Tirs au but' not in part
    assert '1/2' in part and '2/3 (67 %)' in part


def test_no_shooter_coded_means_no_table():
    html, _ = generate_report(HEAD + '1,7:00,A,,tir,but,\n')
    assert 'id="tirsJoueuseSituation"' not in html


def test_lost_sprint_is_rejected_not_counted_as_won():
    """P1-32 : « swim_off,lost » (autre outil) ou « sprint,perdu » ne doit pas compter un sprint gagné."""
    rows, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,8:00,A,3,sprint,perdu\n'
                                  '2,8:00,B,4,sprint,gagne\n3,8:00,A,3,sprint,\n')
    assert len(rows) == 2 and errors == ["ligne 2 : sprint : coder l'équipe qui GAGNE le sprint (issue vide ou « gagne »)"]
    S = ev.compute(rows)
    assert (S['equipes']['A']['sprints'], S['equipes']['B']['sprints']) == (1, 1)


def test_players_csv_has_goals_and_shots_by_situation():
    from analytics.stats_export import players_csv
    rows, _ = ev.load_events(HEAD + BODY)
    lines = players_csv(ev.compute(rows)).splitlines()
    head = lines[0].split(',')
    a4 = next(l.split(',') for l in lines[1:] if l.split(',')[1] == '4')
    assert a4[head.index('buts_superiorite')] == '1' and a4[head.index('tirs_superiorite')] == '2'
    assert a4[head.index('tirs_jeu_place')] == '1' and a4[head.index('buts_penalty')] == '0'


def test_unknown_situation_is_rejected_not_silently_kept():
    """P1-34 : une situation inconnue était gardée telle quelle (tir compté dans aucune situation)."""
    rows, errors = ev.load_events(HEAD + '1,7:00,A,4,tir,but,powerplayy\n1,6:00,A,4,tir,but,egalite\n'
                                  '1,5:00,A,4,tir,but,superiorite\n')
    assert len(rows) == 2 and len(errors) == 1 and "situation inconnue 'powerplayy'" in errors[0]
    assert {r['situation'] for r in rows} == {'jeu_place', 'superiorite'}


def test_unknown_possession_issue_is_rejected():
    """P1-35 : issue de possession inconnue rejetée et listée ; vide accepté (non codée) ; fin_28s = temps écoulé."""
    rows, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,,possession,butt\n'
                                  '1,6:00,A,,possession,\n1,5:00,B,,possession,fin_28s\n1,4:00,A,,possession,perte\n')
    assert len(rows) == 3 and len(errors) == 1 and "issue de possession inconnue 'butt'" in errors[0]
    assert [r['issue'] for r in rows] == ['', 'fin_30s', 'perte']


def test_substitution_without_cap_is_rejected():
    """P1-36 : entrée/sortie sans bonnet rejetée et listée (inutilisable pour le temps de jeu)."""
    rows, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,8:00,A,,entree,\n1,8:00,A,5,entree,\n'
                                  '1,4:00,A,,sortie,\n')
    assert len(rows) == 1 and errors == ['ligne 2 : entree : bonnet de la joueuse obligatoire',
                                         'ligne 4 : sortie : bonnet de la joueuse obligatoire']
