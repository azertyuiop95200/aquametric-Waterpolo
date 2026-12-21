"""Séance de tirs au but : jamais comptée dans le score ni dans les statistiques du match."""
from analytics import events as ev
from analytics.app_bridge import coding_summary, merge_csv_files, score_check
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _match_csv():
    rows = []
    for i in range(10):  # 10–10 dans le temps réglementaire
        rows.append(f'{i % 4 + 1},{7 - i % 7}:00,A,{i % 5 + 2},tir,but,jeu_place,,,,,')
        rows.append(f'{i % 4 + 1},{7 - i % 7}:30,B,{i % 5 + 2},tir,but,jeu_place,,,,,')
    # séance : A 4/5, B 3/5
    for i in range(5):
        rows.append(f'5,0:00,A,{i + 2},tir,{"but" if i < 4 else "arret"},tirs_au_but,,,,,')
        rows.append(f'5,0:00,B,{i + 2},tir,{"but" if i < 3 else "hors_cadre"},tirs_au_but,,,,,')
    return HEAD + '\n'.join(rows) + '\n'


def test_compute_keeps_match_score_and_reports_shootout_apart():
    rows, errors = ev.load_events(_match_csv())
    assert not errors
    S = ev.compute(rows)
    assert (S['equipes']['A']['buts'], S['equipes']['B']['buts']) == (10, 10)
    assert S['equipes']['A']['tirs'] == 10 and S['equipes']['B']['arrets'] == 0
    assert 5 not in S['periodes']
    assert S['tirs_au_but']['A'] == {'tirs': 5, 'buts': 4}
    assert S['tirs_au_but']['B'] == {'tirs': 5, 'buts': 3}
    assert S['tirs_au_but']['vainqueur'] == 'A'
    # les tirs de la séance ne gonflent pas les stats individuelles
    assert all(c.get('tirs', 0) <= 2 for c in S['joueuses'].values())


def test_no_shootout_gives_none():
    rows, _ = ev.load_events(HEAD + '1,5:00,A,3,tir,but,,,,,,\n')
    assert ev.compute(rows)['tirs_au_but'] is None


def test_shootout_situation_reserved_to_shots_and_period_positive():
    rows, errors = ev.load_events(HEAD + '5,0:00,A,3,faute,,tirs_au_but,,,,,\n0,5:00,A,3,tir,but,,,,,,\n')
    assert not rows and len(errors) == 2


def test_report_header_shows_match_score_and_shootout_line():
    html, errors = generate_report(_match_csv(), team_names=('Nice', 'Lille'))
    assert not errors
    assert '10 – 10' in html
    assert 'id="tirsAuBut"' in html and 'vainqueur : Nice' in html
    assert '<th>P5</th>' not in html and '<th>Prol. 1</th>' not in html  # P2-122 : libellé des prolongations


def test_import_period_label_tab_and_summary():
    csv = HEAD + '4,1:00,A,3,tir,but,,,,,,\nTAB,,A,3,tir,but,,,,,,\nTAB,,B,4,shot,saved,,,,,,\nPSO,,B,5,tir,but,,,,,,\n'
    text, parsed, errors, _ = merge_csv_files([('feuille.csv', csv)])
    assert not errors, errors
    summary = coding_summary(text)
    assert summary['score'] == {'A': 1, 'B': 0}
    assert summary['periods'] == [4]
    assert summary['shootout']['A']['buts'] == 1 and summary['shootout']['B'] == {'tirs': 2, 'buts': 1}
    assert summary['shootout']['vainqueur'] is None
    assert len(summary['timeline']) == 4  # la séance reste visible dans la chronologie
    assert [e['periode'] for e in summary['timeline']].count('TAB') == 3


def test_score_check_accepts_scoreboard_including_shootout():
    so = {'A': {'tirs': 5, 'buts': 4}, 'B': {'tirs': 5, 'buts': 3}}
    res = score_check({'A': 10, 'B': 10}, {'left': 13, 'right': 14}, so)
    assert res['status'] == 'concordant' and 'tirs au but inclus' in res['message']
    assert score_check({'A': 10, 'B': 10}, {'left': 10, 'right': 10}, so)['status'] == 'concordant'
    assert score_check({'A': 10, 'B': 10}, {'left': 15, 'right': 9}, so)['status'] == 'ecart'
