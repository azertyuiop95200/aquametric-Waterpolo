"""P1-1130 : JSON dont les joueuses d'une action sont une liste d'objets étiquetés par rôle
(« players: [{role: shooter, number: 5}, {role: assist, number: 4}] », « participants: [{type: shooter, player: {...}}] »).

Avant : colonne « players [2 objets] » non lue : but sans tireuse, passe décisive perdue, gardienne perdue (un seul objet :
colonnes « players role / players number » non lues). Jamais choisi : deux objets du même rôle, rôle qui nomme une colonne
statistique, rôle déjà écrit dans l'action (l'objet reste une colonne listée non lue).
"""
import json

from analytics.app_bridge import merge_csv_files

GOAL = {'period': 1, 'clock': '3:00', 'team': 'A', 'type': 'shot', 'result': 'goal'}


def _read(*items):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(list(items)).encode())], conflicts=conflicts)
    assert not errors
    return parsed, conflicts


def test_shooter_and_assist_objects_are_read():
    parsed, _ = _read({**GOAL, 'players': [{'role': 'shooter', 'number': 5}, {'role': 'assist', 'number': 4}]})
    assert parsed[0]['joueur'] == '5' and parsed[0]['joueur2'] == '4' and parsed[0]['issue'] == 'but'


def test_role_shapes_nested_player_name_and_goalkeeper():
    parsed, _ = _read(
        {**GOAL, 'participants': [{'type': 'shooter', 'player': {'number': 5}}, {'type': 'assist', 'player': {'number': 4}}]},
        {**GOAL, 'clock': '2:00', 'participants': [{'kind': 'Scorer', 'player': 7}, {'kind': 'Assist', 'player': 'Dupont'}]},
        {**GOAL, 'clock': '1:00', 'result': 'saved',
         'players': [{'role': 'Shooter', 'cap': 9, 'name': 'Ana'}, {'role': 'Goalkeeper', 'number': 1}]},
    )
    assert [(p['joueur'], p['joueur2']) for p in parsed[:2]] == [('5', '4'), ('7', 'Dupont')]
    assert parsed[2]['joueur'] == '9' and parsed[2]['gardienne'] == '1' and parsed[2]['issue'] == 'arret'


def test_single_assist_object_next_to_written_player():
    parsed, _ = _read({**GOAL, 'player': 5, 'players': [{'role': 'assist', 'number': 4}]})
    assert parsed[0]['joueur'] == '5' and parsed[0]['joueur2'] == '4'


def test_role_already_written_never_overrides_and_is_listed_unread():
    parsed, conflicts = _read({**GOAL, 'player': 6, 'players': [{'role': 'shooter', 'number': 5},
                                                                {'role': 'assist', 'number': 4}]})
    assert parsed[0]['joueur'] == '6' and parsed[0]['joueur2'] == '4'
    assert any('players shooter number' in c for c in conflicts)


def test_ambiguous_lists_never_chosen():
    parsed, conflicts = _read(
        {**GOAL, 'players': [{'role': 'shooter', 'number': 5}, {'role': 'shooter', 'number': 4}]},
        {**GOAL, 'clock': '2:00', 'players': [{'number': 5}, {'number': 4}]},
        {**GOAL, 'clock': '1:00', 'players': [{'role': 'team', 'number': 5}, {'role': 'assist', 'number': 4}]},
    )
    assert all(p['joueur'] == '' and p['joueur2'] == '' for p in parsed)
    assert any('players [2 objets]' in c for c in conflicts)


def test_unknown_role_listed_unread_known_role_read():
    parsed, conflicts = _read({**GOAL, 'players': [{'role': 'shooter', 'number': 5}, {'role': 'fouled', 'number': 4}]})
    assert parsed[0]['joueur'] == '5' and parsed[0]['joueur2'] == ''
    assert any('fouled' in c for c in conflicts)


def test_same_match_flat_and_role_list_give_same_stats():
    flat = [{**GOAL, 'clock': f'{m}:00', 'player': 5 + m % 3, 'assist': 2 + m % 2} for m in range(1, 7)]
    listed = [{**{k: v for k, v in e.items() if k not in ('player', 'assist')},
               'players': [{'role': 'assist', 'number': e['assist']}, {'role': 'shooter', 'number': e['player']}]}
              for e in flat]
    a, _ = _read(*flat)
    b, _ = _read(*listed)
    keys = ('periode', 'chrono', 'equipe', 'joueur', 'joueur2', 'type', 'issue')
    assert [{k: p[k] for k in keys} for p in a] == [{k: p[k] for k in keys} for p in b]
