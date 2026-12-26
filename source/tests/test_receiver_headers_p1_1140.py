"""P1-1140 : bonnet de la receveuse (« Receiver # », « Receiver number ») jamais lu comme passeuse décisive d'un tir ;
autres noms de la colonne receveuse (« Pass to », « Passe à », « Destinataire »…) lus sur les lignes « passe »."""
import json

import pytest

from analytics.app_bridge import _header_map, merge_csv_files


def _rows(header, pass_value='4', shot_value='9'):
    csv = (f'Period,Clock,Team,Event,Result,Player,{header}\n'
           f'1,7:00,A,Pass,Complete,5,{pass_value}\n1,6:50,A,Shot,Goal,4,{shot_value}\n').encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not errors
    return [(r['type'], r['joueur'], r['joueur2']) for r in rows]


@pytest.mark.parametrize('header', ['Receiver #', 'Receiver number', 'Receiver no', 'Receveuse n°', 'Receiver cap'])
def test_receiver_cap_never_an_assist(header):
    # avant : ('tir', '4', '9') = passe décisive inventée pour #9 (la receveuse d'une autre action)
    assert _rows(header) == [('passe', '5', '4'), ('tir', '4', '')]


@pytest.mark.parametrize('header', ['Pass to', 'Passed to', 'Passe à', 'Passe vers', 'Destinataire', 'Receiving player',
                                    'Recipient player', 'Receiver name', 'Receptor', 'Ricevitore'])
def test_receiver_synonyms_read_on_passes_only(header):
    # avant : colonne non lue, réseau de passes vide
    assert _rows(header) == [('passe', '5', '4'), ('tir', '4', '')]


# « Pass from » / « Passer » : lus depuis P1-1160 comme « Passeur » (tests dans test_action_object_players_p1_1160.py).
@pytest.mark.parametrize('header', ['To', 'Target'])
def test_vague_headers_stay_unread(header):
    assert _header_map([header]).get(header) not in ('joueur', 'joueur2', 'gardienne')


@pytest.mark.parametrize('order', [('Assist #', 'Receiver #'), ('Receiver #', 'Assist #')])
def test_assist_and_receiver_caps_side_by_side(order):
    a, b = order
    values = {'Assist #': ('', '5'), 'Receiver #': ('4', '9')}
    csv = (f'Period,Clock,Team,Event,Result,Player,{a},{b}\n'
           f'1,7:00,A,Pass,Complete,5,{values[a][0]},{values[b][0]}\n'
           f'1,6:50,A,Shot,Goal,4,{values[a][1]},{values[b][1]}\n').encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not errors
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', '4'), ('tir', '4', '5')]


def test_json_receiver_object():
    events = [{'period': 1, 'clock': '7:00', 'team': 'A', 'event': 'Pass', 'result': 'Complete',
               'player': {'number': 5}, 'receiver': {'number': 4}},
              {'period': 1, 'clock': '6:50', 'team': 'A', 'event': 'Shot', 'result': 'Goal',
               'player': {'number': 4}, 'receiver': {'number': 9}}]
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': events}).encode())])
    assert not errors
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', '4'), ('tir', '4', '')]
