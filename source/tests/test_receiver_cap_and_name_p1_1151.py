"""P1-1151 : receveuse écrite « receiver: {name, number} » (colonnes « receiver » + « receiver number ») : le bonnet identifie la
receveuse, le nom est gardé comme son nom. Avant : le NOM prenait la place du bonnet et le bonnet était listé « non lu »."""
import json

import pytest

from analytics.app_bridge import _header_map, merge_csv_files


@pytest.mark.parametrize('key', ['receiver', 'pass_recipient', 'recipient', 'pass receiver'])
@pytest.mark.parametrize('order', [('name', 'number'), ('number', 'name')])
def test_json_receiver_object_with_name_and_cap(key, order):
    receiver = {order[0]: {'name': 'Durand', 'number': 4}[order[0]], order[1]: {'name': 'Durand', 'number': 4}[order[1]]}
    events = [{'period': 1, 'clock': '7:00', 'team': 'A', 'event': 'Pass', 'result': 'Complete', 'player': 5, key: receiver},
              {'period': 1, 'clock': '6:50', 'team': 'A', 'event': 'Shot', 'result': 'Goal', 'player': 4,
               key: {'name': 'Martin', 'number': 9}}]
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': events}).encode())], conflicts=conflicts)
    assert not errors
    # avant : ('passe', '5', 'Durand', '') et « receiver number » non lue
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', '4'), ('tir', '4', '')]
    assert not any('non lues' in c for c in conflicts)


def test_receiver_cap_wins_whatever_the_column_order():
    for cols in (['Player', 'Receiver', 'Receiver #'], ['Player', 'Receiver #', 'Receiver']):
        mapping = _header_map(cols)
        assert mapping['Receiver #'] == 'joueur2', cols


def test_receiver_name_never_fills_a_shot():
    csv = (b'Period,Clock,Team,Event,Result,Player,Receiver,Receiver #\n'
           b'1,7:00,A,Pass,Complete,5,Durand,4\n1,6:50,A,Shot,Goal,4,Martin,\n')
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not errors
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', '4'), ('tir', '4', '')]


def test_passer_and_receiver_cap_and_name():
    csv = (b'Periode,Chrono,Equipe,Type,Issue,Joueur,Passeuse,Receveuse,Receveuse #\n'
           b'1,7:00,A,passe,reussie,5,,Durand,4\n1,6:50,A,tir,but,4,9,,\n')
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not errors
    # le bonnet de la receveuse est lu, jamais son nom à la place (avant : selon l'ordre des colonnes)
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', '4'), ('tir', '4', '9')]
