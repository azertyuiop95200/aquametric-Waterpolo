"""P2-455 : situation « ? » / « n/a » / « Unknown » rejetée « situation inconnue » (but perdu du score) ; zone « - » / « ? »
gardée comme zone déclarée « - ». Maintenant : situation non codée (jamais « jeu placé », P1-345), zone vide."""
import csv
import io

import pytest

from analytics.app_bridge import merge_csv_files


def _row(zone, situation):
    text, _, errors, _ = merge_csv_files(
        [('x.csv', f'periode;chrono;equipe;joueur;type;issue;zone;situation\n1;5:00;A;7;tir;but;{zone};{situation}\n')])
    assert not errors, errors
    (row,) = csv.DictReader(io.StringIO(text))
    return row['zone'], row['situation']


@pytest.mark.parametrize('value', ['?', 'n/a', 'N/A', 'Unknown', 'Inconnu'])
def test_sentinel_situation_is_not_coded(value):
    assert _row('', value) == ('', 'non_codee')


@pytest.mark.parametrize('value', ['-', '?', 'n/a', '—'])
def test_sentinel_zone_is_empty(value):
    assert _row(value, '')[0] == ''


def test_dash_situation_and_real_values_unchanged():
    assert _row('-', '-') == ('', '')
    assert _row('aile', '6c5') == ('aile', 'superiorite')
