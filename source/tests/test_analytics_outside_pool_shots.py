"""P1-155 : tir localisé hors du bassin = compté, mais exclu des zones, distances, cartes et du choix de tir."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.pool import Pool

CSV = ('periode,chrono,equipe,joueur,type,issue,situation,x,y\n'
       '1,7:00,A,4,tir,but,,50,-5\n'       # impossible : 50 m du but, hors largeur
       '1,6:00,A,4,tir,but,,-2,10\n'       # derrière la ligne de but
       '1,5:00,A,5,tir,arret,,4,10\n')     # valide


def test_outside_positions_are_not_located_but_shots_still_count():
    rows, errors = ev.load_events(CSV)
    assert not errors
    S = ev.compute(rows, Pool())
    A = S['equipes']['A']
    assert (A['tirs'], A['buts']) == (3, 2)
    assert A['par_zone'] == {'2-5 m axe': {'tirs': 1, 'buts': 0, 'pct': 0.0}}
    assert A['distance_tir_moy'] == 4.0
    assert A['choix_tir']['tirs_localises'] == 1
    assert S['qualite']['tirs_localises'] == 1 and S['qualite']['tirs_hors_bassin'] == 2
    msg = [m for m in S['coherence'] if 'hors du bassin' in m]
    assert msg and '2 tirs localisés hors du bassin' in msg[0] and 'exclus des zones' in msg[0]
    # Les lignes d'origine ne sont pas modifiées (la position saisie reste dans le codage).
    assert rows[0]['x'] == 50.0


def test_report_no_longer_shows_impossible_distance():
    html, _ = generate_report(CSV)
    assert 'distance moyenne 4.0 m' in html or 'distance moyenne 4,0 m' in html
    assert '27.1 m' not in html and '27,1 m' not in html


def test_inside_margin_kept():
    rows, _ = ev.load_events('periode,chrono,equipe,type,issue,x,y\n1,7:00,A,tir,but,25.3,20.4\n')
    assert ev.compute(rows, Pool())['qualite']['tirs_hors_bassin'] == 0
