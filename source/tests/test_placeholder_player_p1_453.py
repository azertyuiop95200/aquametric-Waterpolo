"""P1-453 : case joueuse / passeuse / gardienne « vide » écrite (« - », « ? », « n/a », « none », « Inconnu »…) devenait une
joueuse : passe décisive créditée à « none », buteuse « - » dans le tableau des joueuses."""
import csv
import io

import pytest

from analytics import events
from analytics.app_bridge import merge_csv_files


def _rows(body, header='periode;chrono;equipe;joueur;type;issue;joueur2;gardienne'):
    text, _, errors, _ = merge_csv_files([('x.csv', f'{header}\n{body}\n')])
    assert not errors, errors
    return text, list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize('value', ['-', '—', '?', '/', 'n/a', 'N/A', 'none', 'Unknown', 'Inconnu', 'Inconnue', 'No assist'])
def test_placeholder_assist_is_no_assist(value):
    _, (row,) = _rows(f'1;5:00;A;7;tir;but;{value};{value}')
    assert (row['joueur'], row['joueur2'], row['gardienne']) == ('7', '', '')


def test_placeholder_scorer_is_unknown_and_no_fake_player():
    text, _ = _rows('1;5:00;A;-;tir;but;none;\n1;4:00;A;8;tir;but;?;')
    rows, errors = events.load_events(text)
    stats = events.compute(rows)
    assert not errors
    players = {cap for team, cap in stats['joueuses']}
    assert players & {'-', 'none', '?'} == set()
    assert all(not v.get('passes_dec') for v in stats['joueuses'].values())


def test_real_caps_unchanged():
    _, (row,) = _rows('1;5:00;A;7;tir;but;5;1')
    assert (row['joueur'], row['joueur2'], row['gardienne']) == ('7', '5', '1')
