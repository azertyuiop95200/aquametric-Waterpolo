"""P1-1152 : joueuse rangée un niveau plus bas dans un JSON (« assist: {player: {number: 8}} », « pass: {recipient: {number: 4}} ») :
avant, colonne « … [objet] » listée non lue (passe décisive / receveuse perdues)."""
import json

from analytics.app_bridge import merge_csv_files


def _read(event, **fields):
    item = {'period': 1, 'clock': '7:00', 'team': 'A', 'result': 'Complete', 'event': event, **fields}
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': [item]}).encode())], conflicts=conflicts)
    assert not errors
    return rows, [c for c in conflicts if 'non lues' in c]


def test_nested_pass_recipient():
    rows, unread = _read('Pass', player={'number': 5}, **{'pass': {'recipient': {'number': 4, 'name': 'Durand'}}})
    assert [(r['type'], r['joueur'], r['joueur2'], r['nom_joueur2']) for r in rows] == [('passe', '5', '4', 'Durand')]
    assert not unread


def test_nested_assist_player_with_name():
    rows, unread = _read('Shot', result='Goal', player={'number': 4}, assist={'player': {'number': 8, 'name': 'Lea'}})
    assert [(r['type'], r['joueur'], r['joueur2'], r['nom_joueur2']) for r in rows] == [('tir', '4', '8', 'Lea')]
    assert not unread


def test_nested_goalkeeper_player():
    rows, unread = _read('Shot', result='Saved', player=4, goalkeeper={'player': {'number': 1}})
    assert rows[0]['gardienne'] == '1' and not unread


def test_written_column_never_replaced():
    rows, unread = _read('Shot', result='Goal', player={'number': 4}, assist={'player': {'number': 8}}, **{'assist number': 9})
    assert rows[0]['joueur2'] == '9' and any('assist player [objet]' in c for c in unread)


def test_non_player_objects_stay_unread():
    rows, unread = _read('Shot', result='Goal', player=4, location={'pos': {'x': 3, 'y': 4}})
    assert rows[0]['joueur2'] == '' and any('location pos [objet]' in c for c in unread)
    rows, unread = _read('Shot', result='Goal', player=4, shot={'shooter': {'number': 5}})
    assert rows[0]['joueur'] == '4' and any('shot shooter [objet]' in c for c in unread)
