"""P2-40 : fautes personnelles par joueuse et par période dans le rapport statistique."""
from analytics import events as ev
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,joueur2\n'
BODY = ('1,7:00,A,4,exclusion,,9\n2,6:00,A,4,exclusion,,\n3,5:10,A,4,penalty_concede,,8\n'
        '1,3:00,B,7,exclusion,,\n2,2:00,B,,exclusion,,\n')


def test_counts_by_player_and_period():
    rows, errors = ev.load_events(HEAD + BODY)
    assert not errors, errors
    d = ev.compute(rows)['fautes_joueuse_periode']
    assert d[('A', '4')]['periodes'] == {1: 1, 2: 1, 3: 1}
    assert d[('A', '4')]['total'] == 3 and d[('A', '4')]['definitive'] == (3, 310)
    assert d[('B', '7')] == dict(periodes={1: 1}, total=1, definitive=None)
    assert ('B', '') not in d  # fautive non codée : non attribuée


def test_report_table():
    html, _ = generate_report(HEAD + BODY)
    assert 'id="fautesJoueusePeriode"' in html
    part = html.split('id="fautesJoueusePeriode"')[1].split('</table>')[0]
    assert '<th>P1</th>' in part and '<th>P3</th>' in part and '<th>P4</th>' not in part
    assert '⛔' in part and 'P3 05:10' in part


def test_no_fouls_no_table():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but,\n')
    assert 'id="fautesJoueusePeriode"' not in html


def test_players_csv_has_fouls_by_period():
    from analytics.stats_export import players_csv
    rows, _ = ev.load_events(HEAD + BODY)
    lines = players_csv(ev.compute(rows)).splitlines()
    head = lines[0].split(',')
    assert head[-3:] == ['fautes_perso_p1', 'fautes_perso_p2', 'fautes_perso_p3']
    b7 = next(l.split(',') for l in lines[1:] if l.split(',')[1] == '7')
    assert b7[-3:] == ['1', '0', '0']


def test_video_time_going_backwards_is_flagged():
    """P1-37 : instant vidéo qui recule alors que le match avance -> signalé (jamais corrigé)."""
    head = 'periode,chrono,equipe,joueur,type,issue,video_s\n'
    ok = head + '1,7:00,A,4,tir,but,100\n1,6:00,B,5,tir,arret,170\n1,6:00,B,5,passe,reussie,168\n2,8:00,A,4,tir,but,900\n'
    rows, _ = ev.load_events(ok)
    assert not [c for c in ev.compute(rows)['coherence'] if 'qui recul' in c]
    rows, _ = ev.load_events(head + '1,7:00,A,4,tir,but,600\n2,7:00,A,4,tir,but,120\n2,6:00,A,4,tir,but,\n')
    msgs = [c for c in ev.compute(rows)['coherence'] if 'qui recul' in c]
    assert len(msgs) == 1 and msgs[0].startswith('1 instant vidéo qui recule') and 'P2 07:00 à 120 s' in msgs[0]


def test_players_csv_fouls_columns_for_every_coded_period():
    """P2-518 : période codée sans aucune faute -> colonne présente à 0 (mesuré), jamais absente."""
    from analytics.stats_export import players_csv
    rows, _ = ev.load_events(HEAD + '1,7:00,A,4,tir,but,\n2,6:00,A,4,exclusion,,\n4,3:00,B,7,tir,arret,\n')
    lines = players_csv(ev.compute(rows)).splitlines()
    head = lines[0].split(',')
    assert head[-3:] == ['fautes_perso_p1', 'fautes_perso_p2', 'fautes_perso_p4'] and 'fautes_perso_p3' not in head
    a4 = next(l.split(',') for l in lines[1:] if l.split(',')[1] == '4')
    assert a4[-3:] == ['0', '1', '0']


def test_players_csv_no_named_foul_no_columns():
    from analytics.stats_export import players_csv
    rows, _ = ev.load_events(HEAD + '1,7:00,A,4,tir,but,\n2,6:00,A,,exclusion,,\n')
    assert 'fautes_perso_p' not in players_csv(ev.compute(rows)).splitlines()[0]


def test_report_table_lists_every_coded_period():
    """P2-518 : P4 codée sans faute apparaît dans le tableau (« – »), pas masquée."""
    html, _ = generate_report(HEAD + BODY + '4,3:00,B,7,tir,arret,\n')
    part = html.split('id="fautesJoueusePeriode"')[1].split('</table>')[0]
    assert '<th>P4</th>' in part
