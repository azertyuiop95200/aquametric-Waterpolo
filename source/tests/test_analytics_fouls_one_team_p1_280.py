"""P1-280 : fautes ordinaires codées pour une seule équipe (ex. un fichier par équipe, seul celui de Nice note les
fautes). Avant, l'autre équipe affichait « Fautes ordinaires 0 » et « 0 » pour chaque joueuse : un zéro impossible au
water-polo (faute sifflée sur presque chaque possession), seulement non codé."""
from analytics.cli import generate_report
from analytics.events import compute, load_events, player_stat_measured
from analytics.stats_export import players_csv

CSV = """periode,chrono,equipe,joueur,type,issue,situation
1,7:30,A,5,tir,but,jeu_place
1,7:00,A,3,faute,,
1,6:40,A,4,faute,,
1,6:10,B,10,tir,arret,jeu_place
1,5:00,B,11,tir,but,jeu_place
1,4:00,B,12,interception,,
"""

BOTH = CSV + "1,3:00,B,11,faute,,\n"


def _S(csv):
    rows, err = load_events(csv)
    assert not err
    return compute(rows)


def test_other_team_fouls_unknown():
    S = _S(CSV)
    assert S['fautes_inconnues'] == ['B']
    assert player_stat_measured(S, 'A', ('faute',)) is True
    assert player_stat_measured(S, 'B', ('faute',)) is False
    assert player_stat_measured(S, 'B', ('interception',)) is True  # autres types : règle P1-103 inchangée


def test_both_teams_coded_measured():
    S = _S(BOTH)
    assert S['fautes_inconnues'] == []
    assert player_stat_measured(S, 'B', ('faute',)) is True


def test_report_and_csv_show_dash():
    html, err = generate_report(CSV, team_names=('Nice', 'Lille'))
    assert not err
    row = html.split('<td>Fautes ordinaires</td>', 1)[1].split('</tr>', 1)[0]
    assert row.startswith('<td>2</td><td>–</td>')
    assert 'Fautes ordinaires de Lille non codées' in html
    lines = [l.split(',') for l in players_csv(_S(CSV)).splitlines()]
    i = lines[0].index('fautes_ordinaires')
    fouls = {(r[0], r[1]): r[i] for r in lines[1:]}
    assert fouls[('Équipe A', '3')] == '1' and fouls[('Équipe A', '5')] == '0'
    assert all(v == '' for (team, _), v in fouls.items() if team == 'Équipe B')


def test_no_extra_note_when_whole_team_uncoded():
    one = "periode,chrono,equipe,joueur,type,issue,situation\n" + "".join(
        f"1,{7 - i // 4}:{59 - i % 4 * 10:02d},A,{3 + i % 4},{'faute' if i % 2 else 'tir'},{'' if i % 2 else 'arret'},\n"
        for i in range(24))  # ≥ ONE_TEAM_MIN_EVENTS actions : codage d'une seule équipe (P1-245)
    html, err = generate_report(one, team_names=('Nice', 'Lille'))
    assert not err
    assert 'Fautes ordinaires de Lille non codées' not in html
    row = html.split('<td>Fautes ordinaires</td>', 1)[1].split('</tr>', 1)[0]
    assert row.endswith('<td>–</td>')
