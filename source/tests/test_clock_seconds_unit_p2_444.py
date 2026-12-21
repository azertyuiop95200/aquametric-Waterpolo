"""P2-444 : chrono en secondes restantes écrit avec son unité (« 465 s », « 45sec ») refusé « illisible » alors que
« 465 » (sans unité) est lu."""
import csv
import io

import pytest

from analytics.app_bridge import merge_csv_files


def _chrono(value):
    text, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;{value};A;7;tir;but\n')])
    rows = list(csv.DictReader(io.StringIO(text)))
    return (rows[0]['chrono'] if rows else None), errors


@pytest.mark.parametrize('raw,clock', [('465s', '465'), ('465 s', '465'), ('45sec', '45'), ('30 secondes', '30'),
                                       ('45,5 s', '45.5'), ('12 seconds', '12')])
def test_seconds_with_unit_read_like_bare_seconds(raw, clock):
    assert _chrono(raw) == (clock, [])


def test_seconds_beyond_period_still_rejected():
    clock, errors = _chrono('600 s')
    assert clock is None and errors
