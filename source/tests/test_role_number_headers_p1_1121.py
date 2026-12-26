"""P1-1121 : bonnet d'une joueuse écrit « <rôle> number » (« shooter: {number: 5} » en JSON -> colonne « shooter number »).

Avant : « Shooter number », « Scorer #», « Shooter cap », « Player2 number » non lues : buts et tirs sans tireuse,
passes décisives perdues (seules « player number », « assist number » et « … numero » étaient lues). Seuls les rôles de
joueuse (joueuse, passeuse / receveuse / provoqueuse, gardienne) sont ainsi lus : « Event number », « Team number »
ne deviennent jamais le type ou l'équipe.
"""
import json

import pytest

from analytics.app_bridge import _header_map, merge_csv_files


@pytest.mark.parametrize('header, key', [
    ('Shooter number', 'joueur'), ('Scorer #', 'joueur'), ('Shooter cap', 'joueur'), ('Buteuse bonnet', 'joueur'),
    ('Player2 number', 'joueur2'), ('Player 2 number', 'joueur2'), ('Goalie jersey', 'gardienne'),
    ('player number', 'joueur'), ('assist number', 'joueur2'),
])
def test_role_number_headers(header, key):
    assert _header_map([header]).get(header) == key


@pytest.mark.parametrize('header', ['Event number', 'Team number', 'Action #', 'Result number'])
def test_non_player_numbers_never_become_a_stat_column(header):
    assert _header_map([header]).get(header) not in ('type', 'equipe', 'periode', 'issue', 'joueur', 'joueur2')


def test_json_shooter_and_second_player_objects():
    first = [{'period': 1, 'clock': '7:00', 'team': 'A', 'type': 'shot', 'result': 'goal', 'shooter': {'number': 5},
              'assist': {'number': 3}}]
    second = [{'period': 1, 'clock': '6:00', 'team': 'A', 'type': 'shot', 'result': 'goal', 'player': 7,
               'player2': {'number': 4}}]
    for doc, want in ((first, ('5', '3')), (second, ('7', '4'))):
        _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(doc).encode())])
        assert not errors, errors
        assert (parsed[0]['joueur'], parsed[0]['joueur2']) == want


def test_csv_shooter_number_column():
    text = 'periode,chrono,equipe,Shooter number,Assist,type,issue\n1,7:00,A,5,3,tir,but\n'
    _, parsed, errors, _ = merge_csv_files([('a.csv', text.encode())])
    assert not errors, errors
    assert (parsed[0]['joueur'], parsed[0]['joueur2']) == ('5', '3')


def test_cap_beats_name_of_the_same_role():
    doc = [{'period': 1, 'clock': '7:00', 'team': 'A', 'type': 'shot', 'result': 'goal',
            'shooter': {'name': 'Dupont', 'number': 5}}]
    _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(doc).encode())])
    assert not errors, errors
    assert parsed[0]['joueur'] == '5'
