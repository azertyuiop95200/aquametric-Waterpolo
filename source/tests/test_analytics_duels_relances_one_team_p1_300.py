"""P1-300 : duels / relances codés pour une seule équipe -> l'autre affichait « 0/0 (–) » et « 0 » duel gagné."""
from analytics.events import compute, load_events, player_stat_measured
from analytics.report import build

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
BASE = "1,7:00,A,5,tir,but,\n1,6:00,B,4,tir,but,\n2,5:00,B,6,tir,arret,\n3,4:00,A,7,tir,hors_cadre,\n"
CSV = HEAD + BASE + "1,7:30,B,5,duel,gagne,\n2,4:00,B,1,relance,reussie,\n2,3:00,A,9,interception,,\n"


def _defense_row(html, label):
    d = html.index('id="defense"')
    i = html.index(label, d)
    return html[i:html.index('</tr>', i)]


def test_one_side_duels_relances_unknown():
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert S['inconnus_un_cote']['duel'] == ['A'] and S['inconnus_un_cote']['relance'] == ['A']
    assert S['inconnus_un_cote']['passe'] == []
    assert not player_stat_measured(S, 'A', ('duel',)) and player_stat_measured(S, 'B', ('duel',))
    html = build(S, events=rows)
    duels = _defense_row(html, 'Duels gagnés')
    assert '0/0' not in duels and '1/1' in duels  # avant : « 0/0 (–) » pour A
    rel = _defense_row(html, 'Relances de la gardienne')
    assert '0/0' not in rel and '1/1' in rel
    act = _defense_row(html, 'Actions défensives')
    assert 'hors contres, duels' in act  # A : interceptions seulement ; B : hors contres


def test_both_sides_coded_unchanged():
    rows, _ = load_events(CSV + "3,2:00,A,6,duel,perdu,\n3,1:00,A,1,relance,ratee,\n")
    S = compute(rows)
    assert S['inconnus_un_cote'] == {'passe': [], 'duel': [], 'relance': []}
    html = build(S, events=rows)
    assert '0/1' in _defense_row(html, 'Duels gagnés') and '0/1' in _defense_row(html, 'Relances de la gardienne')


def test_player_duels_column_dash():
    rows, _ = load_events(CSV)
    html = build(compute(rows), events=rows)
    i = html.index('Équipe A #5', html.index('Reçues</th>'))
    row = html[i:html.index('</tr>', i)]
    cells = row.split('<td')
    assert 'data-v="0"' not in cells[15]  # colonne « Duels + » : « – » pour l'équipe A
