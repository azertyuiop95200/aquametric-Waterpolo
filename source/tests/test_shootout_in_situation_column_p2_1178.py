"""P2-1178 : séance de tirs au but écrite dans la colonne SITUATION (« Tirs au but », « TAB », « Shootout », « PSO »),
période vide ou « 5 », sans chrono : avant, chaque tir était rejeté « periode manquante » / « chrono manquant » (séance
perdue). Période « T.A.B. » (avec points) : avant « periode illisible ». Lus comme « TAB » en période."""
import pytest

from analytics import events as ev
from analytics.app_bridge import merge_csv_files

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue,Situation\n'
BASE = '1,7:00,A,5,tir,but,\n4,1:00,B,4,tir,but,\n'


def _merge(lines):
    out = merge_csv_files([('x.csv', H + BASE + ''.join(l + '\n' for l in lines))], conflicts=[])
    rows, errors = ev.load_events(out[0])
    assert not errors
    return out[2], rows


@pytest.mark.parametrize('per,sit', [('T.A.B.', ''), ('', 'Tirs au but'), ('', 'TAB'), ('', 'Shootout'), ('', 'PSO'),
                                     ('', 'tirs_au_but'), ('5', 'Shootout'), ('P5', 'Tirs au but'), ('', 'Shoot-out')])
def test_shootout_shots_are_read(per, sit):
    errors, rows = _merge([f'{per},,A,7,tir,but,{sit}', f'{per},,B,3,tir,arret,{sit}'])
    assert errors == []
    match, shootout = ev.split_shootout(rows)
    assert [(e['equipe'], e['issue']) for e in shootout] == [('A', 'but'), ('B', 'arret')]
    S = ev.compute(rows)
    assert (S['equipes']['A']['buts'], S['equipes']['B']['buts']) == (1, 1)  # jamais ajoutés au score
    assert S['tirs_au_but']['vainqueur'] == 'A'


def test_shootout_situation_with_a_written_clock_is_unchanged():
    # chrono écrit : lecture native inchangée (période et chrono gardés, situation tirs_au_but)
    errors, rows = _merge(['5,0:00,A,7,tir,but,tirs_au_but'])
    assert errors == []
    assert [e['periode'] for e in rows if e['situation'] == ev.SHOOTOUT] == [5]


def test_regular_row_without_period_still_rejected():
    errors, _ = _merge([',,A,7,tir,but,'])
    assert any('periode manquante' in e for e in errors)


def test_non_shot_in_shootout_still_rejected():
    errors, _ = _merge([',,A,7,exclusion,,Tirs au but'])
    assert errors and 'tirs_au_but' in errors[0]
