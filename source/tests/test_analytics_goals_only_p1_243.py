"""P1-243 : feuille de buteuses (seuls des tirs « but », aucun tir manqué codé) -> tirs, réussite, cadrage et arrêts
non mesurés (« – » / cellule vide), jamais « 100 % de réussite » ni « 0 % d'arrêts »."""
from analytics.cli import generate_report
from analytics import events as ev
from analytics.pool import Pool
from analytics.stats_export import periods_csv, players_csv, teams_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne\n'
GOALS = HEAD + '1,7:10,A,7,tir,but,,1\n1,5:00,B,3,tir,but,,1\n2,6:00,A,4,tir,but,,1\n'


def _stats(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return ev.compute(rows, Pool.for_category('femmes'), {'A': 'Lyon', 'B': 'Nice'})


def test_goals_only_report_does_not_claim_conversion_or_saves():
    S = _stats(GOALS)
    assert S['tirs_manques_mesures'] is False
    html, _ = generate_report(GOALS)
    assert 'Réussite au tir % (buts seuls codés)' in html and 'Arrêts % (buts seuls codés)' in html
    assert 'id="butsSeulsCodes"' in html
    assert 'Lyon — 2 buts</h3>' in html or 'Équipe A — 2 buts</h3>' in html
    assert '— 2/2 (100 %)</h3>' not in html
    assert '<tr><td>% arrêts</td><td>–</td><td>–</td></tr>' in html


def test_goals_only_exports_leave_attempts_empty():
    S = _stats(GOALS)
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Buts'] == ['2', '1']
    for label in ('Tirs', 'Réussite au tir %', 'Tirs cadrés', 'Arrêts', 'Arrêts %'):
        assert team[label] == ['', ''], label
    header, *lines = players_csv(S).strip().split('\n')
    cols = header.split(',')
    for line in lines:
        cells = dict(zip(cols, line.split(',')))
        assert cells['buts'] in ('0', '1', '2') and cells['tirs'] == '' and cells['tirs_cadres'] == ''
        assert cells['gardienne_arrets'] == '' and cells['tirs_jeu_place'] == ''
    per_header, *per = periods_csv(S).strip().split('\n')
    i = per_header.split(',').index('pct_tir')
    assert {line.split(',')[i] for line in per} == {''}


def test_one_missed_shot_makes_attempts_measured_again():
    text = GOALS + '2,3:00,B,5,tir,arret,,1\n'
    S = _stats(text)
    assert S['tirs_manques_mesures'] is True
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Tirs'] == ['2', '2'] and team['Réussite au tir %'] == ['100', '50']
    html, _ = generate_report(text)
    assert 'butsSeulsCodes' not in html and '(buts seuls codés)' not in html
