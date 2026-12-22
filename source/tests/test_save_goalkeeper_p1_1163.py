"""P1-1163 : gardienne rangée dans l'objet « save » d'un tir (JSON « save: {goalkeeper: 1} ») ou colonne « Save goalkeeper » :
avant, non lue (arrêt sans gardienne, stats de gardienne incomplètes)."""
import json

import pytest

from analytics.app_bridge import _header_map, merge_csv_files


def _json(**fields):
    item = {'period': 1, 'clock': '7:00', 'team': 'A', **fields}
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': [item]}).encode())], conflicts=conflicts)
    return rows, errors, [c for c in conflicts if 'non lues' in c]


@pytest.mark.parametrize('goalkeeper', [1, {'number': 1}, {'number': 1, 'name': 'G'}])
def test_save_object(goalkeeper):
    rows, errors, unread = _json(event='Shot', result='Saved', player=5, save={'goalkeeper': goalkeeper})
    assert [(r['type'], r['issue'], r['joueur'], r['gardienne']) for r in rows] == [('tir', 'arret', '5', '1')]
    assert not errors and not unread


@pytest.mark.parametrize('header', ['Save goalkeeper', 'Save goalie', 'Saving goalkeeper'])
def test_csv_header(header):
    assert _header_map([header]).get(header) == 'gardienne'
