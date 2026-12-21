"""P1-333 (passage 181) : tirs saisis hors du bassin (P1-155) — la page résultat (coding_summary) ne les retirait pas des
tirs localisés : « Tirs, cadrage, conversion ● Mesuré » sur la page résultat et « ◐ Partiel » dans le rapport complet du
même match, sans l'alerte « hors du bassin ». La couverture dit aussi « hors du bassin » au lieu de « sans position »."""
from analytics import advanced
from analytics import events as ev
from analytics.app_bridge import coding_summary
from analytics.pool import Pool

CSV = ('periode,chrono,equipe,joueur,type,issue,x,y\n'
       '1,07:00,A,4,tir,but,22,10\n1,06:00,B,7,tir,arret,-3,4\n1,05:00,A,5,tir,hors_cadre,40,5\n1,04:00,B,3,tir,but,,\n')


def _shots(rows):
    return next(r for r in rows if r['famille'].startswith('Tirs'))


def test_result_summary_matches_report_on_outside_shots():
    pool = Pool.for_category('femmes')
    summary = coding_summary(CSV, pool=pool)
    row = _shots(summary['coverage'])
    assert row['statut'] == 'Partiel'
    assert '1 sur 4 sans position, 2 hors du bassin : coordonnées à vérifier' in row['prerequis']
    assert any('hors du bassin' in c for c in summary['coherence'])
    rows, _ = ev.load_events(CSV)
    report_row = _shots(advanced.coverage(ev.drop_outside_positions(rows, pool)))
    assert report_row == row


def test_all_outside_shots_wording():
    rows, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue,x,y\n1,07:00,A,4,tir,but,-5,4\n'
                             '1,06:00,B,7,tir,arret,-3,4\n')
    row = _shots(advanced.coverage(ev.drop_outside_positions(rows, Pool.for_category('femmes'))))
    assert 'zones de tir (2 sur 2 hors du bassin : coordonnées à vérifier)' in row['prerequis']
    assert 'sans position' not in row['prerequis']


def test_inside_shots_still_measured_on_result_page():
    summary = coding_summary('periode,chrono,equipe,joueur,type,issue,x,y\n1,07:00,A,4,tir,but,22,10\n'
                             '1,06:00,B,7,tir,arret,3,9\n', pool=Pool.for_category('femmes'))
    assert _shots(summary['coverage'])['statut'] == 'Mesuré'
