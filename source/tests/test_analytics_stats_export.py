"""Export tableur équipes / joueuses : vide = non mesuré, jamais un zéro inventé."""
import csv
import io

from analytics.events import compute, load_events
from analytics.stats_export import players_csv, teams_csv

CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,tir,but,jeu_place,3,
1,6:00,B,4,tir,arret,jeu_place,,1
1,5:00,A,3,interception,,,,
"""


def _table(text):
    return list(csv.reader(io.StringIO(text)))


def test_players_csv_blank_for_uncoded_types_and_zero_for_coded():
    rows, err = load_events(CSV)
    assert not err
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    t = _table(players_csv(S))
    head = t[0]
    by = {(r[0], r[1]): dict(zip(head, r)) for r in t[1:]}
    p5, p3 = by[('Nice', '5')], by[('Nice', '3')]
    assert p5['buts'] == '1' and p5['tirs'] == '1' and p5['interceptions'] == '0'
    assert p3['passes_decisives'] == '1' and p3['interceptions'] == '1'
    assert p5['contres'] == '' and p5['passes'] == '' and p5['minutes'] == '' and p5['plus_moins'] == ''
    gk = by[('Nice', '1')]
    assert gk['gardienne_arrets'] == '1' and gk['gardienne_tirs_cadres_subis'] == '1'


def test_teams_csv_blank_when_not_measured():
    rows, _ = load_events(CSV)
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    t = {r[0]: r[1:] for r in _table(teams_csv(S))}
    assert t['indicateur'] == ['Nice', 'Lille']
    assert t['Buts'] == ['1', '0'] and t['Arrêts'] == ['1', '0'] and t['Réussite au tir %'] == ['100', '0']
    assert t['Possessions'] == ['', ''] and t['Contres'] == ['', ''] and t['Interceptions'] == ['1', '0']
