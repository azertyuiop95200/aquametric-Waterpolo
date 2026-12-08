"""P1-251 : feuille de buteuses d'UNE équipe à côté d'un codage complet de l'autre -> tirs / réussite / cadrage de
cette équipe et arrêts de la gardienne adverse non mesurés (avant : « 4/4 (100 %) » et « 0 % d'arrêts » affirmés)."""
from analytics.cli import generate_report
from analytics import events as ev
from analytics.pool import Pool
from analytics.stats_export import periods_csv, players_csv, teams_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne\n'
# A : codage complet (buts, arrêts, hors cadre) ; B : seulement ses 4 buts (feuille de buteuses).
MIXED = HEAD + (
    '1,7:10,A,7,tir,but,,1\n1,6:30,A,4,tir,arret,,1\n1,5:00,B,3,tir,but,,1\n1,4:00,A,9,tir,hors_cadre,,\n'
    '2,6:00,B,5,tir,but,,1\n2,5:00,A,7,tir,arret,,1\n3,4:00,B,3,tir,but,,1\n4,2:00,B,8,tir,but,,1\n4,1:00,A,4,tir,but,,1\n')


def _stats(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return ev.compute(rows, Pool.for_category('femmes'), {'A': 'Lyon', 'B': 'Nice'})


def test_team_flags_and_helper():
    S = _stats(MIXED)
    assert S['tirs_manques_mesures'] is True
    assert S['tirs_manques_mesures_equipe'] == {'A': True, 'B': False}
    assert ev.shots_measured(S, 'A') is True and ev.shots_measured(S, 'B') is False
    # Ancien snapshot sans la clé par équipe : mesuré.
    old = dict(S)
    old.pop('tirs_manques_mesures_equipe')
    assert ev.shots_measured(old, 'B') is True


def test_report_blanks_goals_only_team_and_opponent_goalkeeper():
    html, _ = generate_report(MIXED)
    assert 'id="butsSeulsCodesEquipe"' in html
    assert '— 4/4 (100 %)</h3>' not in html and '— 4 buts</h3>' in html
    # A reste mesurée : 2 buts sur 5 tirs.
    assert '— 2/5 (40 %)</h3>' in html
    assert 'Réussite au tir % (buts seuls codés pour une équipe)' in html
    assert 'Arrêts % (buts seuls codés pour une équipe)' in html
    # Gardienne de A (tirs de B) inconnue ; gardienne de B (tirs de A, complets) mesurée : 2 arrêts / 4 cadrés.
    assert '<tr><td>% arrêts</td><td>–</td><td>50 %</td></tr>' in html


def test_exports_blank_only_unknown_side():
    S = _stats(MIXED)
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Buts'] == ['2', '4']
    assert team['Tirs'] == ['5', ''] and team['Réussite au tir %'] == ['40', '']
    assert team['Tirs cadrés'] == ['4', '']
    assert team['Arrêts'] == ['', '2'] and team['Arrêts %'] == ['', '50']
    header, *lines = players_csv(S).strip().split('\n')
    cols = header.split(',')
    for line in lines:
        cells = dict(zip(cols, line.split(',')))
        if cells['equipe'] == 'Nice':
            assert cells['tirs'] == '' and cells['tirs_cadres'] == ''
        else:
            assert cells['tirs'] != ''
        if cells['joueuse'] == '1':
            # Gardienne de Nice : tirs de Lyon complets -> 2 arrêts sur 4 cadrés ; gardienne de Lyon : inconnue.
            expected = ('4', '2', '2') if cells['equipe'] == 'Nice' else ('', '', '')
            assert (cells['gardienne_tirs_cadres_subis'], cells['gardienne_arrets'], cells['gardienne_buts_encaisses']) == expected
    per_header, *per = periods_csv(S).strip().split('\n')
    hc = per_header.split(',')
    for line in per:
        cells = dict(zip(hc, line.split(',')))
        if cells['equipe'] == 'Nice':
            assert cells['tirs'] == '' and cells['pct_tir'] == ''
        else:
            assert cells['arrets'] == '' and cells['tirs_cadres_adverses'] == ''


def test_small_perfect_team_stays_measured():
    """Moins de 3 buts sans tir manqué : rien d'anormal dans un codage complet (P1-243 testait déjà 2/2)."""
    text = HEAD + '1,7:10,A,7,tir,but,,1\n1,6:30,A,4,tir,arret,,1\n1,5:00,B,3,tir,but,,1\n2,6:00,B,5,tir,but,,1\n'
    S = _stats(text)
    assert S['tirs_manques_mesures_equipe'] == {'A': True, 'B': True}
    html, _ = generate_report(text)
    assert 'butsSeulsCodesEquipe' not in html and 'pour une équipe)' not in html


def test_coverage_marks_shots_and_saves_partial():
    from analytics import advanced
    head = 'periode,chrono,equipe,joueur,type,issue,situation,x,y\n'
    loc = lambda team, issue, t: f'1,{t},{team},3,tir,{issue},,5,10\n'
    text = head + ''.join([loc('A', 'but', '7:00'), loc('A', 'arret', '6:50'), loc('A', 'hors_cadre', '6:40'),
                           loc('B', 'but', '6:00'), loc('B', 'but', '5:00'), loc('B', 'but', '4:00'),
                           '1,3:00,A,1,relance,reussie,,,\n', '1,2:00,B,1,relance,reussie,,,\n'])
    rows, errors = ev.load_events(text)
    assert not errors
    st = {r['famille']: r['statut'] for r in advanced.coverage(rows)}
    assert st['Buts et score'] == 'Mesuré'
    assert st['Tirs, cadrage, conversion'] == 'Partiel'
    assert st['Gardiennes, arrêts, relances'] == 'Partiel'
    # Même codage avec un tir manqué de B : tout redevient mesuré.
    rows, _ = ev.load_events(text + loc('B', 'arret', '1:00'))
    st = {r['famille']: r['statut'] for r in advanced.coverage(rows)}
    assert st['Tirs, cadrage, conversion'] == 'Mesuré' and st['Gardiennes, arrêts, relances'] == 'Mesuré'


def test_coding_summary_shot_count_unknown_for_goals_only_team():
    from analytics.app_bridge import coding_summary
    summary = coding_summary(MIXED)
    assert summary['score'] == {'A': 2, 'B': 4}
    assert summary['shots'] == {'A': 5, 'B': None}
