"""P2-45 : export tableur par période — vide = non mesuré, jamais un zéro inventé."""
import csv
import io

from analytics.events import compute, load_events
from analytics.stats_export import periods_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _rows(body):
    rows, err = load_events(HEAD + body)
    assert not err
    t = list(csv.reader(io.StringIO(periods_csv(compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})))))
    return t[0], [dict(zip(t[0], r)) for r in t[1:]]


def test_one_line_per_team_and_period():
    head, rows = _rows('1,7:00,A,4,tir,but,\n2,6:00,B,2,tir,arret,\n')
    assert head[:4] == ['equipe', 'periode', 'buts', 'encaisses']
    by = {(r['equipe'], r['periode']): r for r in rows}
    assert set(by) == {('Nice', '1'), ('Nice', '2'), ('Lille', '1'), ('Lille', '2')}
    assert by[('Nice', '1')]['buts'] == '1' and by[('Lille', '1')]['encaisses'] == '1'
    assert by[('Nice', '2')]['arrets'] == '1' and by[('Nice', '2')]['tirs_cadres_adverses'] == '1'


def test_uncoded_columns_are_blank():
    _, rows = _rows('1,7:00,A,4,tir,but,\n')
    r = rows[0]
    assert r['possessions'] == '' and r['exclusions_obtenues'] == '' and r['sup_occasions'] == '' and r['pertes'] == ''
    _, rows = _rows('1,7:00,A,4,tir,but,\n1,6:00,B,3,exclusion,,\n')
    r = next(x for x in rows if x['equipe'] == 'Nice')
    assert r['exclusions_obtenues'] == '1' and r['sup_occasions'] == '1' and r['possessions'] == ''
