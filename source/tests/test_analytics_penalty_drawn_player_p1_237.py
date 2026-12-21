"""P1-237 : un penalty provoqué n'est plus compté dans les « exclusions provoquées » de la joueuse.

Avant, la colonne individuelle « Excl. prov. » (et ``exclusions_provoquees`` de l'export CSV) additionnait exclusions
et penalties provoqués : la somme des joueuses dépassait le total d'équipe « Exclusions obtenues ». Les penalties
obtenus ont maintenant leur colonne, comme sur les feuilles officielles et le total d'équipe.
"""
import csv
import io
import re

from analytics.cli import generate_report
from analytics.events import compute, load_events, player_stat_measured
from analytics.stats_export import players_csv

CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2
1,7:00,B,2,penalty_concede,,,9
1,6:58,A,9,tir,but,penalty,
1,5:00,B,3,exclusion,,,11
1,4:00,A,4,exclusion,,,7
1,3:00,B,5,penalty_concede,,,
"""


def _S():
    rows, err = load_events(CSV)
    assert not err
    return compute(rows)


def test_player_counts_split_and_match_team_totals():
    S = _S()
    P = S['joueuses']
    assert P[('A', '9')].get('excl_provoquees', 0) == 0 and P[('A', '9')]['penalties_obtenus'] == 1
    assert P[('A', '11')]['excl_provoquees'] == 1 and P[('A', '11')].get('penalties_obtenus', 0) == 0
    team_excl = S['equipes']['A']['exclusions_obtenues']
    assert sum(c.get('excl_provoquees', 0) for (t, _), c in P.items() if t == 'A') == team_excl == 1


def test_measured_per_foul_type():
    S = _S()
    # B : l'exclusion de A porte la provocatrice (n°7) ; aucun penalty de A -> penalties obtenus non mesurés (type
    # codé dans le match, mais aucune faute de ce type pour B : 0 mesuré, comme les autres colonnes).
    assert player_stat_measured(S, 'B', ('exclusion',), provoked=True)
    # A : un penalty de B sans provocatrice, un avec : mesuré (total partiel, comme avant pour la colonne réunie).
    assert player_stat_measured(S, 'A', ('penalty_concede',), provoked=True)
    rows, _ = load_events("periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"
                          "1,7:00,B,2,penalty_concede,,,\n1,5:00,B,3,exclusion,,,11\n")
    S2 = compute(rows)
    assert player_stat_measured(S2, 'A', ('exclusion',), provoked=True)
    assert not player_stat_measured(S2, 'A', ('penalty_concede',), provoked=True)


def test_csv_and_report_columns():
    t = list(csv.reader(io.StringIO(players_csv(_S()))))
    by = {(r[0], r[1]): dict(zip(t[0], r)) for r in t[1:]}
    a9 = next(v for (eq, j), v in by.items() if j == '9')
    assert a9['exclusions_provoquees'] == '0' and a9['penalties_obtenus'] == '1'
    html, _ = generate_report(CSV)
    section = html[html.index('<section id="joueuses">'):]
    head = re.findall(r'<th[^>]*>([^<]*)</th>', section[:section.index('</thead>')])
    row = re.search(r'#9</td>(.*?)</tr>', section).group(1)
    cells = dict(zip(head[1:], re.findall(r'<td[^>]*>([^<]*)</td>', row)))
    assert cells['Excl. prov.'] == '0' and cells['Pen. obt.'] == '1'
