"""P1-964 : colonne « Provoquée par » / « Drawn by » (joueuse adverse qui a provoqué l'exclusion ou le penalty) : avant, « colonne non lue »."""
import pytest

from analytics import events as ev
from analytics.app_bridge import IGNORED_PREFIX, merge_csv_files, team_aliases
from analytics.stats_export import players_csv

ALIASES = team_aliases('Granville', 'Cherbourg')


@pytest.mark.parametrize('header', ['Provoquée par', 'Obtenue par', 'Drawn by', 'Provoqué par'])
def test_who_drew_the_foul(header):
    said = []
    text = (f'Quart;Chrono;Équipe;Bonnet;Action;Passeuse;{header}\n1;7:00;Granville;5;Exclusion;;4\n1;6:00;Cherbourg;3;Penalty concédé;;7\n'
            '1;5:00;Granville;5;But;8;\n1;4:00;Granville;6;Exclusion;;oui\n')
    _csv, rows, errors, _dup = merge_csv_files([('m.csv', text)], aliases=ALIASES, conflicts=said)
    assert errors == [] and not any(c.startswith(IGNORED_PREFIX) for c in said)
    assert [(r['type'], r['joueur2']) for r in rows] == [('exclusion', '4'), ('penalty_concede', '7'), ('tir', '8'), ('exclusion', '')]
    lines = players_csv(ev.compute(rows, None, {'A': 'A', 'B': 'B'})).split('\n')
    column = lines[0].split(',').index('exclusions_provoquees')
    assert next(line for line in lines if line.startswith('B,4,')).split(',')[column] == '1'
