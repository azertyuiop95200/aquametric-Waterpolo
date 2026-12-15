"""P2-452 : « Ausschluss » / « Herausstellung » (exclusion, allemand), « Pogodak » / « Zgoditak » (but, croate / slovène),
« Gol atılan » (but, turc) refusés « type inconnu » ; « Fünfmeter » lu comme « penalty » (refusé seul, lu avec une issue)."""
import csv
import io

import pytest

from analytics.app_bridge import merge_csv_files


def _import(kind, issue=''):
    text, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;5:00;A;7;{kind};{issue}\n')])
    return list(csv.DictReader(io.StringIO(text))), errors


@pytest.mark.parametrize('word,kind,issue', [('Ausschluss', 'exclusion', ''), ('Ausschlüsse', 'exclusion', ''),
                                             ('Herausstellung', 'exclusion', ''), ('Pogodak', 'tir', 'but'),
                                             ('Zgoditak', 'tir', 'but'), ('Gol atılan', 'tir', 'but')])
def test_read(word, kind, issue):
    rows, errors = _import(word)
    assert not errors and (rows[0]['type'], rows[0]['issue']) == (kind, issue)


def test_fuenfmeter_needs_an_issue():
    rows, errors = _import('Fünfmeter')
    assert rows == [] and 'penalty' in errors[0]
    rows, errors = _import('Fünfmeter', 'Tor')
    assert not errors and (rows[0]['type'], rows[0]['issue'], rows[0]['situation']) == ('tir', 'but', 'penalty')
