"""P1-458 : exclusions codées pour une seule équipe (l'autre : aucune face à 6, P1-335) — le détail PAR PÉRIODE
affirmait encore « 0 » exclusion obtenue (rapport) et « 0 » supériorité (tableur des périodes) pour l'équipe dont
l'adversaire n'a aucune faute codée, alors que le total d'équipe était « non mesuré »."""
import csv
import io
import re

from analytics import report
from analytics.events import compute, load_events
from analytics.stats_export import periods_csv, teams_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
BODY = ''.join(f'{p},{c},A,{n},exclusion,,\n' for p, c, n in
               ((1, '6:56', 11), (1, '5:00', 5), (2, '4:00', 6), (3, '3:00', 7), (4, '2:00', 8), (4, '1:00', 9)))
BODY += '1,4:00,A,3,tir,but,\n2,3:00,B,4,tir,but,\n'


def _stats():
    rows, err = load_events(HEAD + BODY)
    assert not err
    return compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})


def test_periods_csv_leaves_floored_powerplays_blank():
    S = _stats()
    t = list(csv.reader(io.StringIO(periods_csv(S))))
    rows = [dict(zip(t[0], r)) for r in t[1:]]
    nice = [r for r in rows if r['equipe'] == 'Nice']
    assert len(nice) == 4
    assert all(r['sup_occasions'] == '' and r['exclusions_obtenues'] == '' for r in nice)
    team = {r[0]: r for r in csv.reader(io.StringIO(teams_csv(S)))}
    assert team['Supériorités (occasions)'][1] == '' and team['Exclusions obtenues'][1] == ''
    # Lille : exclusions obtenues = fautes de Nice, codées -> mesurées, total = somme des périodes.
    lille = [r for r in rows if r['equipe'] == 'Lille']
    assert sum(int(r['exclusions_obtenues']) for r in lille) == 6 == int(team['Exclusions obtenues'][2])
    assert sum(int(r['sup_occasions']) for r in lille) == 6


def test_report_period_table_shows_dash_for_unknown_exclusions_obtained():
    html = report.build(_stats())
    tables = re.findall(r'<th>Excl\. obtenues</th>.*?</table>', html, re.S)
    assert len(tables) == 2
    cells = lambda tb: [re.findall(r'<td>(.*?)</td>', tr)[6] for tr in re.findall(r'<tr><td>P\d</td>.*?</tr>', tb)]
    assert cells(tables[0]) == ['–'] * 4  # Nice : fautes de Lille non codées
    assert cells(tables[1]) == ['2', '1', '1', '2']  # Lille : fautes de Nice codées


def test_both_sides_coded_unchanged():
    rows, _ = load_events(HEAD + BODY + '2,2:00,B,4,exclusion,,\n')
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    t = list(csv.reader(io.StringIO(periods_csv(S))))
    nice = {r[1]: dict(zip(t[0], r)) for r in t[1:] if r[0] == 'Nice'}
    assert nice['2']['exclusions_obtenues'] == '1' and nice['2']['sup_occasions'] == '1'
    assert nice['1']['exclusions_obtenues'] == '0'
