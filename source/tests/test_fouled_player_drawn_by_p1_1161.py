"""P1-1161 : joueuse victime de la faute (« Fouled », « Fouled player », « Victime », « Faute sur ») et bonnet d'un objet
JSON « drawn_by: {number: 3} » lus comme la provocatrice (P1-964). Avant : colonnes non lues (exclusions provoquées perdues).
Exclusion d'issue « obtenue » avec une provocatrice : toujours rejetée (équipe fautive inconnue)."""
import json

import pytest

from analytics.app_bridge import merge_csv_files


def _json(**fields):
    item = {'period': 1, 'clock': '7:00', 'team': 'A', **fields}
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': [item]}).encode())], conflicts=conflicts)
    return [(r['type'], r['joueur'], r['joueur2']) for r in rows], errors, [c for c in conflicts if 'non lues' in c]


@pytest.mark.parametrize('key', ['drawn_by', 'fouled', 'fouled_player', 'victim'])
def test_json_object_cap(key):
    rows, errors, unread = _json(event='Exclusion', player={'number': 7}, **{key: {'number': 3}})
    assert rows == [('exclusion', '7', '3')] and not errors and not unread


def test_json_object_cap_wins_over_name():
    rows, _, _ = _json(event='Exclusion', player=7, drawn_by={'name': 'Durand', 'number': 3})
    assert rows == [('exclusion', '7', '3')]


@pytest.mark.parametrize('header', ['Fouled', 'Fouled player', 'Victime', 'Faute sur', 'Drawn by #'])
def test_csv_columns(header):
    csv = (f'Period,Clock,Team,Event,Result,Player,{header}\n'
           f'1,7:00,A,Exclusion,,7,3\n1,6:50,A,Shot,Goal,4,9\n').encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not errors
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('exclusion', '7', '3'), ('tir', '4', '')]


def test_drawn_issue_still_rejected():
    csv = b'Period,Clock,Team,Event,Result,Player,Fouled\n1,7:00,A,Exclusion,Drawn,7,3\n'
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not rows and len(errors) == 1


def test_drawn_by_on_a_shot_listed_unread():
    rows, _, unread = _json(event='Shot', result='Goal', player=4, fouled=3)
    assert rows == [('tir', '4', '')] and any('fouled' in c for c in unread)
    rows, _, unread = _json(event='Exclusion', player=7, fouled=3)
    assert rows == [('exclusion', '7', '3')] and not unread
