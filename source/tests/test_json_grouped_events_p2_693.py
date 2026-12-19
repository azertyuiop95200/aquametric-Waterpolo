"""P2-693 : export JSON dont les actions sont rangées par groupe (période, équipe).

Avant : le groupe (« {period: 1, events: [...]} ») était lu comme une action sans chrono ni type et tout le fichier
refusé « colonnes obligatoires absentes ». Chaque action hérite désormais des valeurs simples de son groupe ; une
contradiction entre le groupe et l'action n'est jamais tranchée (action rejetée et listée)."""
import json

from analytics.app_bridge import merge_csv_files, team_aliases

ALIASES = team_aliases('Lyon', 'Nice')


def _merge(doc):
    text, _, errors, _ = merge_csv_files([('m.json', json.dumps(doc).encode())], aliases=ALIASES)
    return [line.split(',')[:6] for line in text.strip().splitlines()[1:]], errors


def test_actions_grouped_by_period_inherit_the_period():
    rows, errors = _merge({'match': {'home': 'Lyon'}, 'periods': [
        {'period': 1, 'events': [{'clock': '7:30', 'team': 'Lyon', 'player': '7', 'type': 'shot', 'outcome': 'goal'},
                                 {'clock': '6:10', 'team': 'Nice', 'player': '3', 'type': 'shot', 'outcome': 'saved'}]},
        {'period': 2, 'events': [{'clock': '5:00', 'team': 'Nice', 'player': '4', 'type': 'shot', 'outcome': 'goal'}]},
    ]})
    assert errors == []
    assert rows == [['1', '7:30', 'A', '7', 'tir', 'but'], ['1', '6:10', 'B', '3', 'tir', 'arret'],
                    ['2', '5:00', 'B', '4', 'tir', 'but']]


def test_actions_grouped_by_team_inherit_the_team():
    rows, errors = _merge([
        {'team': 'Lyon', 'actions': [{'quarter': 1, 'clock': '7:00', 'cap': 5, 'action': 'shot', 'result': 'goal'}]},
        {'team': 'Nice', 'actions': [{'quarter': 1, 'clock': '6:00', 'cap': 2, 'action': 'shot', 'result': 'goal'}]},
    ])
    assert errors == []
    assert sorted(r[2] for r in rows) == ['A', 'B']
    assert len(rows) == 2


def test_action_contradicting_its_group_is_rejected_not_chosen():
    rows, errors = _merge({'periods': [{'period': 1, 'events': [
        {'clock': '7:30', 'team': 'Lyon', 'player': '7', 'type': 'shot', 'outcome': 'goal'},
        {'periode': 2, 'clock': '6:00', 'team': 'Lyon', 'player': '8', 'type': 'shot', 'outcome': 'goal'},
    ]}]})
    assert rows == [['1', '7:30', 'A', '7', 'tir', 'but']]
    assert any('groupe n° 1, action n° 2' in e and 'différent' in e for e in errors), errors


def test_group_with_two_action_lists_is_rejected_and_listed():
    rows, errors = _merge({'periods': [
        {'period': 1, 'events': [{'clock': '7:30', 'team': 'Lyon', 'type': 'shot', 'outcome': 'goal'}],
         'actions': [{'clock': '7:00', 'team': 'Nice', 'type': 'shot', 'outcome': 'goal'}]},
        {'period': 2, 'events': [{'clock': '5:00', 'team': 'Nice', 'type': 'shot', 'outcome': 'goal'}]},
    ]})
    assert rows == [['2', '5:00', 'B', '', 'tir', 'but']]
    assert any('groupe n° 1' in e and "plusieurs listes d'actions" in e for e in errors), errors


def test_flat_list_keeps_its_references():
    _, errors = _merge([{'period': 1, 'clock': '7:30', 'team': 'Lyon', 'type': 'shot', 'outcome': 'goal'}, 'But du 7'])
    assert any(e.startswith('m.json, action n° 2') for e in errors), errors


def test_action_with_detail_list_is_not_split_into_several_actions():
    rows, errors = _merge([{'period': 1, 'clock': '7:30', 'team': 'Lyon', 'type': 'shot', 'outcome': 'goal',
                            'data': [{'x': 3, 'y': 4}, {'x': 5, 'y': 6}]}])
    assert [r[4:6] for r in rows] == [['tir', 'but']]


def test_actions_grouped_by_player_inherit_cap_and_team():
    rows, errors = _merge({'players': [
        {'cap': 7, 'team': 'Lyon', 'actions': [{'period': 1, 'clock': '7:00', 'type': 'shot', 'outcome': 'goal'},
                                               {'period': 2, 'clock': '3:00', 'type': 'exclusion'}]},
        {'cap': 3, 'team': 'Nice', 'actions': [{'period': 1, 'clock': '6:00', 'type': 'shot', 'outcome': 'goal'}]},
    ]})
    assert errors == []
    assert rows == [['1', '7:00', 'A', '7', 'tir', 'but'], ['2', '3:00', 'A', '7', 'exclusion', ''],
                    ['1', '6:00', 'B', '3', 'tir', 'but']]
