"""P1-103 : actions d'une équipe toutes codées SANS joueuse = colonne individuelle inconnue (« – » / vide), pas « 0 »."""
import csv
import io
import re

from analytics.events import compute, load_events, player_stat_measured
from analytics.report import build
from analytics.stats_export import players_csv

# A : exclusions subies codées sans provocatrice ; interceptions de A sans joueuse. B : exclusion avec fautive.
CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,tir,but,jeu_place,,
1,6:30,B,4,tir,arret,jeu_place,,
1,6:00,B,4,exclusion,,,,
1,5:00,A,,interception,,,,
1,4:00,A,7,exclusion,,,9,
1,3:00,B,9,interception,,,,
"""


def _S():
    rows, err = load_events(CSV)
    assert not err
    return compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})


def test_player_stat_measured_rules():
    S = _S()
    # Interceptions de A toutes sans joueuse : inconnues pour A ; B les attribue : mesurées.
    assert not player_stat_measured(S, 'A', ('interception',))
    assert player_stat_measured(S, 'B', ('interception',))
    # Exclusion provoquée : la faute de B sur A ne porte pas la provocatrice -> inconnue pour A ; celle de A porte la n°9 de B.
    assert not player_stat_measured(S, 'A', ('exclusion', 'penalty_concede'), provoked=True)
    assert player_stat_measured(S, 'B', ('exclusion', 'penalty_concede'), provoked=True)
    # Type jamais codé : non mesuré ; type codé avec joueuse : mesuré.
    assert not player_stat_measured(S, 'A', ('contre',))
    assert player_stat_measured(S, 'A', ('tir',)) and player_stat_measured(S, 'A', ('exclusion',))
    # Ancien instantané sans les nouvelles clés : comportement d'avant (mesuré si le type est codé).
    old = {k: v for k, v in S.items() if k not in ('types_sans_joueuse', 'types_avec_joueuse', 'provocations_sans_joueuse')}
    assert player_stat_measured(old, 'A', ('interception',))


def test_players_csv_blank_instead_of_invented_zero():
    t = list(csv.reader(io.StringIO(players_csv(_S()))))
    by = {(r[0], r[1]): dict(zip(t[0], r)) for r in t[1:]}
    a5, b9 = by[('Nice', '5')], by[('Lille', '9')]
    assert a5['interceptions'] == '' and a5['exclusions_provoquees'] == ''
    assert a5['buts'] == '1' and a5['exclusions_commises'] == '0'
    assert b9['interceptions'] == '1' and b9['exclusions_provoquees'] == '1'


def test_report_player_table_shows_dash_for_unattributed_team_actions():
    html = build(_S())
    section = html[html.index('<section id="joueuses">'):]
    section = section[:section.index('</table>')]
    rows = {re.search(r'</span>([^<]+)</td>', r).group(1): r for r in re.findall(r'<tr><td>.*?</tr>', section)}
    cells = lambda r: re.findall(r'<td[^>]*>([^<]*)</td>', r)
    a5, b9 = cells(rows['Nice #5']), cells(rows['Lille #9'])
    # Colonnes : Min, Buts, Tirs, %, Passes déc., Excl. prov., Excl. com., F. perso, Interc., …
    assert a5[1] == '1' and a5[5] == '–' and a5[8] == '–'
    assert b9[5] == '1' and b9[8] == '1'


def test_passes_received_unknown_when_no_receiver_is_coded():
    """P1-104 : passes de A codées sans receveuse -> « passes reçues » inconnues pour A ; B code la receveuse : mesurées."""
    rows, err = load_events("""periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,passe,reussie,,,
1,6:00,A,3,passe,reussie,,,
1,5:00,B,4,passe,reussie,,8,
""")
    assert not err
    S = compute(rows)
    assert not player_stat_measured(S, 'A', ('passe',), received=True)
    assert player_stat_measured(S, 'B', ('passe',), received=True)
    assert player_stat_measured(S, 'A', ('passe',))  # passes faites : passeuse codée
    t = list(csv.reader(io.StringIO(players_csv(S))))
    by = {(r[0], r[1]): dict(zip(t[0], r)) for r in t[1:]}
    assert by[('Équipe A', '5')]['passes_recues'] == '' and by[('Équipe A', '5')]['passes'] == '1'
    assert by[('Équipe B', '8')]['passes_recues'] == '1'


def test_assists_unknown_for_team_whose_goals_never_carry_the_passer():
    """P1-105 : passeuses codées pour A seulement -> passes décisives de B inconnues (« – »), pas 0 pour chacune."""
    rows, err = load_events("""periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,tir,but,jeu_place,3,
1,6:00,B,4,tir,but,jeu_place,,
1,5:00,B,6,tir,but,penalty,,
""")
    assert not err
    S = compute(rows)
    assert player_stat_measured(S, 'A', (), assist=True)
    assert not player_stat_measured(S, 'B', (), assist=True)
    t = list(csv.reader(io.StringIO(players_csv(S))))
    by = {(r[0], r[1]): dict(zip(t[0], r)) for r in t[1:]}
    assert by[('Équipe A', '3')]['passes_decisives'] == '1' and by[('Équipe A', '5')]['passes_decisives'] == '0'
    assert by[('Équipe B', '4')]['passes_decisives'] == ''
    # Seuls des buts de penalty sans passeuse : rien à inconnaître (pas de passe décisive possible) -> 0.
    rows, _ = load_events("""periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,tir,but,jeu_place,3,
1,5:00,B,6,tir,but,penalty,,
""")
    assert player_stat_measured(compute(rows), 'B', (), assist=True)
