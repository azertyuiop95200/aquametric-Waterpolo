"""P2-195 : arrêts des gardiennes pendant la séance de tirs au but.

Avant, le détail de la séance marquait ✗ tout tir manqué : impossible de distinguer un arrêt de la gardienne d'un tir
hors cadre ou sur le poteau, et les tirs au but (exclus, à juste titre, des statistiques du match) n'apparaissaient
nulle part dans le bilan des gardiennes.
"""
from analytics.cli import generate_report
from analytics.events import compute, load_events

CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,tir,but,jeu_place,,1
1,5:00,B,7,tir,but,jeu_place,,13
TAB,,A,5,tir,but,,,1
TAB,,B,7,tir,arret,,,13
TAB,,A,4,tir,but,,,1
TAB,,B,8,tir,but,,,13
TAB,,A,8,tir,arret,,,1
TAB,,B,9,tir,hors_cadre,,,13
TAB,,A,3,tir,poteau,,,
"""


def test_summary_counts_saves_not_misses():
    rows, err = load_events(CSV)
    assert not err
    gk = compute(rows)['tirs_au_but']['gardiennes']
    # A (gardienne #13) : tirs adverses B -> 1 arrêt, 1 but, 1 hors cadre (pas un arrêt, pas cadré).
    assert gk['A'] == {'arrets': 1, 'cadres_subis': 2, 'par_gardienne': {'13': {'arrets': 1, 'cadres': 2}}}
    # B (gardienne #1) : 2 buts, 1 arrêt, 1 poteau sans gardienne codée (ni arrêt ni cadré).
    assert gk['B'] == {'arrets': 1, 'cadres_subis': 3, 'par_gardienne': {'1': {'arrets': 1, 'cadres': 3}}}


def test_match_goalkeeper_stats_unchanged_by_shootout():
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert S['equipes']['A']['arrets'] == 0 and S['equipes']['B']['arrets'] == 0


def test_report_line():
    html, err = generate_report(CSV, team_names=('Nice', 'Lille'))
    assert not err
    assert 'id="tirsAuButGardiennes"' in html
    line = html[html.index('id="tirsAuButGardiennes"'):]
    line = line[:line.index('</p>')]
    assert 'Nice 1 arrêt sur 2 tirs cadrés (#13 1/2)' in line
    assert 'Lille 1 arrêt sur 3 tirs cadrés (#1 1/3)' in line


def test_no_line_without_shot_on_target():
    csv = ("periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,jeu_place\n"
           "TAB,,A,5,tir,hors_cadre,\nTAB,,B,7,tir,poteau,\n")
    html, err = generate_report(csv)
    assert not err and 'id="tirsAuButDetail"' in html and 'tirsAuButGardiennes' not in html
