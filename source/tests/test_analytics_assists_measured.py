"""P1-83 : passes décisives non mesurées (« – » / vide) quand aucun but ne porte sa passeuse, jamais un zéro inventé."""
import csv
import io

from analytics.events import compute, load_events
from analytics.report import build
from analytics.stats_export import players_csv, teams_csv

NO_ASSIST = """periode,chrono,equipe,joueur,type,issue,situation
1,7:00,A,5,tir,but,jeu_place
1,6:00,B,4,tir,but,jeu_place
"""

WITH_ASSIST = """periode,chrono,equipe,joueur,type,issue,situation,joueur2
1,7:00,A,5,tir,but,jeu_place,3
1,6:00,B,4,tir,but,jeu_place,
"""


def _table(text):
    return list(csv.reader(io.StringIO(text)))


def test_assists_not_measured_without_any_passer():
    rows, err = load_events(NO_ASSIST)
    assert not err
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    assert S['passes_dec_mesurees'] is False
    t = {r[0]: r[1:] for r in _table(teams_csv(S))}
    assert t['Passes décisives'] == ['', '']
    p = _table(players_csv(S))
    head = p[0]
    p5 = next(dict(zip(head, r)) for r in p[1:] if r[1] == '5')
    assert p5['passes_decisives'] == '' and p5['buts'] == '1'
    html = build(S)
    row = html[html.find('id="joueuses"'):]
    row = row[row.find('#5</td>'):]
    row = row[:row.find('</tr>')]
    # minutes, passes déc. … : « – » ; buts / tirs : valeurs.
    cells = row.split('<td data-v=')
    assert cells[5].startswith('"-999">–')  # colonne « passes décisives »


def test_assists_measured_when_one_goal_has_a_passer():
    rows, _ = load_events(WITH_ASSIST)
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    assert S['passes_dec_mesurees'] is True
    t = {r[0]: r[1:] for r in _table(teams_csv(S))}
    # P1-580 : Lille marque sans passeuse codée et sans passe codée -> passes décisives inconnues (P1-105), vide, pas 0.
    assert t['Passes décisives'] == ['1', '']
