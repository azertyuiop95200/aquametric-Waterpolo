"""P2-677 : pertes par dépassement des 30 s (lignes « perte » de raison fin_30s, P2-661) détaillées PAR JOUEUSE : tableau
des joueuses du rapport (« 2 (30 s : 1) ») et colonne « pertes_30s » du tableur joueurs. Vide quand les pertes de
l'équipe ne sont pas codées (jamais 0 supposé)."""
import csv
import io

from analytics.events import compute, load_events
from analytics.report import build
from analytics.stats_export import players_csv

CSV = """periode,chrono,equipe,joueur,type,issue,situation
1,7:00,A,5,perte,fin_30s,
1,6:30,A,5,perte,,
1,6:00,A,7,perte,,
1,5:00,B,4,tir,but,jeu_place
"""


def _S():
    rows, err = load_events(CSV)
    assert not err
    return compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})


def test_player_counts_shot_clock_losses():
    S = _S()
    assert S['joueuses'][('A', '5')]['perte'] == 2 and S['joueuses'][('A', '5')]['pertes_30s'] == 1
    assert S['joueuses'][('A', '7')].get('pertes_30s', 0) == 0


def test_players_csv_column():
    p = list(csv.reader(io.StringIO(players_csv(_S()))))
    head = p[0]
    assert head[-2:] == ['pertes_30s', 'nom']  # aucune faute codée : « nom » reste la dernière colonne
    by = {(r[0], r[1]): dict(zip(head, r)) for r in p[1:]}
    assert by[('Nice', '5')]['pertes_30s'] == '1' and by[('Nice', '7')]['pertes_30s'] == '0'
    assert by[('Lille', '4')]['pertes_30s'] == ''  # aucune perte codée pour Lille : non mesuré, pas 0


def test_report_player_table_shows_share():
    html = build(_S())
    assert '2 <small>(30 s : 1)</small>' in html and 'title="dont 1 dépassement des 30 s"' in html
