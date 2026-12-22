"""P1-1160 : joueuses rangées DANS l'objet de l'action d'un JSON (« shot: {shooter: 5, assist: 4} », « pass: {passer: …,
recipient: …} ») et colonnes anglaises « Passer » / « Pass from » / « Passing player ». Avant : colonnes non lues (but sans
tireuse, passe décisive perdue, passe sans passeuse). Jamais lu quand l'objet ne correspond pas au type de l'action, quand
la joueuse est déjà écrite, ou quand deux clés désignent le même rôle ; sur une passe, une colonne passeuse différente de
la joueuse reste rejetée (« qui a passé à qui ? »)."""
import json

import pytest

from analytics.app_bridge import _header_map, merge_csv_files


def _json(**fields):
    item = {'period': 1, 'clock': '7:00', 'team': 'A', **fields}
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': [item]}).encode())], conflicts=conflicts)
    return [(r['type'], r['joueur'], r['joueur2'], r['gardienne']) for r in rows], errors, [c for c in conflicts if 'non lues' in c]


def test_shot_object_shooter_and_assist():
    rows, errors, unread = _json(event='Shot', result='Goal', shot={'shooter': 5, 'assist': 4})
    assert rows == [('tir', '5', '4', '')] and not errors and not unread


def test_shot_object_nested_player_objects():
    rows, _, unread = _json(type='shot', outcome='goal',
                            shot={'player': {'number': 5}, 'assist': {'player': {'number': 4}}})
    assert rows == [('tir', '5', '4', '')] and not unread


def test_shot_object_goalkeeper():
    rows, _, _ = _json(event='Shot', result='Saved', shot={'shooter': {'number': 5}, 'goalkeeper': {'number': 1}})
    assert rows == [('tir', '5', '', '1')]


def test_pass_object_passer_and_recipient():
    rows, errors, unread = _json(event='Pass', result='Complete',
                                 **{'pass': {'passer': {'number': 5}, 'recipient': {'number': 4}}})
    assert rows == [('passe', '5', '4', '')] and not errors and not unread


def test_other_keys_of_the_object_stay_listed():
    rows, _, unread = _json(event='Shot', result='Goal', shot={'shooter': 5, 'speed': 80})
    assert rows == [('tir', '5', '', '')] and any('shot speed' in c for c in unread)


@pytest.mark.parametrize('fields', [
    {'event': 'Shot', 'result': 'Goal', 'player': 4, 'shot': {'shooter': 5}},          # joueuse déjà écrite
    {'event': 'Pass', 'result': 'Complete', 'shot': {'shooter': 5}},                   # objet d'un autre type
    {'event': 'Shot', 'result': 'Goal', 'shot': {'shooter': 5, 'player': 6}},          # deux tireuses
    {'event': 'Pass', 'result': 'Complete', 'pass': {'player': 5, 'passer': 6}},       # deux passeuses
])
def test_never_chosen(fields):
    rows, _, unread = _json(**fields)
    first = '4' if fields.get('player') else ''
    assert rows[0][1] == first and rows[0][2] == '' and unread


def test_top_level_passer_and_recipient():
    rows, errors, _ = _json(event='Pass', result='Complete', passer=5, recipient=4)
    assert rows == [('passe', '5', '4', '')] and not errors


@pytest.mark.parametrize('header', ['Passer', 'Pass from', 'Passed from', 'Passing player', 'Passer number', 'Passer name'])
def test_english_passer_headers_read(header):
    assert _header_map([header]).get(header) == 'joueur2'


@pytest.mark.parametrize('header', ['Passer', 'Pass from'])
def test_passer_column_rows(header):
    csv = (f'Period,Clock,Team,Event,Result,Player,{header}\n'
           f'1,7:00,A,Pass,Complete,5,5\n'      # même joueuse : passe de 5, receveuse inconnue
           f'1,6:55,A,Pass,Complete,,6\n'       # joueuse vide : c'est la passeuse
           f'1,6:50,A,Shot,Goal,4,5\n'          # tir : passe décisive
           f'1,6:40,A,Pass,Complete,5,4\n').encode()   # différente : qui a passé à qui ? rejetée
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', ''), ('passe', '6', ''), ('tir', '4', '5')]
    assert len(errors) == 1 and 'qui a passé à qui' in errors[0]


def test_type_written_as_named_object():
    # « type: {id: 16, name: Shot} » (StatsBomb) : le type de l'action est lu par sa clé de nom pour vérifier l'objet « shot »
    rows, errors, _ = _json(type={'id': 16, 'name': 'Shot'}, result='Goal',
                            shot={'player': {'name': 'Durand', 'jersey_number': 5}, 'assist': {'name': 'Lea'}})
    assert rows == [('tir', '5', 'Lea', '')] and not errors
