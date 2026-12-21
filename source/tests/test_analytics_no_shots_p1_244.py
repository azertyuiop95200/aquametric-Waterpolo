"""P1-244 : feuille de fautes seule (exclusions / penalties, aucun tir codé) -> score, buts, buts en surnombre et suites
des exclusions non mesurés, jamais « 0 – 0 » ni « supériorité 0/3 · 0 % »."""
from analytics.cli import generate_report
from analytics import events as ev
from analytics.pool import Pool
from analytics.stats_export import teams_csv

FOULS = ('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,exclusion,,\n1,5:00,B,2,exclusion,,\n'
         '2,4:00,A,6,penalty_concede,,\n3,3:00,B,2,exclusion,,\n4,1:00,B,2,exclusion,,\n4,0:40,A,1,temps_mort,,\n')


def test_fouls_only_report_has_no_score_nor_superiority_goals():
    html, errors = generate_report(FOULS)
    assert not errors
    assert '<span class="num">– – –</span>' in html and '<span class="num">0 – 0</span>' not in html
    assert 'id="scoreNonCode"' in html
    assert 'Buts (non codé)' in html
    assert 'supériorité</div><div class="v">–/3 · buts non codés' in html
    assert 'convertit 0/' not in html
    assert 'id="apresExclusion"' not in html and 'id="apresTempsMort"' not in html
    assert '<tr><td>Buts encaissés en infériorité</td><td>–</td><td>–</td></tr>' in html


def test_fouls_only_exports_keep_fouls_and_blank_goals():
    rows, _ = ev.load_events(FOULS)
    S = ev.compute(rows, Pool.for_category('femmes'), {'A': 'Lyon', 'B': 'Nice'})
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Exclusions commises'] == ['1', '3']
    assert team['Supériorités (occasions)'] == ['3', '1']
    assert team['Buts'] == ['', ''] and team['Buts en supériorité'] == ['', '']
