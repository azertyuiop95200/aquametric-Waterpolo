"""P2-448 : bonnet écrit « Bonnet 7 », « Nr. 7 », « Nummer 12 » gardé tel quel (joueuse distincte de « 7 ») ; « 1 GK » /
« 13 Goalie » (marque de gardienne sans parenthèses) lu comme bonnet 1 nommé « GK »."""
import csv
import io

import pytest

from analytics.app_bridge import merge_csv_files


def _player(value):
    text, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;5:00;A;{value};tir;but\n')])
    assert not errors, errors
    (row,) = csv.DictReader(io.StringIO(text))
    return row['joueur'], row['nom']


@pytest.mark.parametrize('raw,cap', [('Bonnet 7', '7'), ('Nr. 7', '7'), ('nr 7', '7'), ('Nummer 12', '12'),
                                     ('1 GK', '1'), ('13 Goalie', '13'), ('1 Gardienne', '1')])
def test_cap_read(raw, cap):
    assert _player(raw) == (cap, '')


@pytest.mark.parametrize('raw', ['GK', 'Bonnet', 'Dupont'])
def test_without_number_unchanged(raw):
    assert _player(raw) == (raw, '')


def test_cap_and_name_unchanged():
    assert _player('7 Dupont') == ('7', 'Dupont')
