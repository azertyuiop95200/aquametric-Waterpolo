import json

from analytics.app_bridge import merge_csv_files
from analytics.json_events import is_json_events, json_to_csv


def _raw(doc):
    return json.dumps(doc).encode('utf-8')


def test_list_of_objects_is_read_like_a_csv_p2_140():
    raw = _raw([
        {'period': 1, 'clock': '5:32', 'team': 'A', 'player': 7, 'type': 'shot', 'result': 'goal'},
        {'period': 1, 'clock': '4:10', 'team': 'B', 'player': 3, 'type': 'shot', 'result': 'saved'},
    ])
    assert is_json_events(raw)
    _, parsed, errors, _ = merge_csv_files([('match.json', raw)])
    assert not errors, errors
    assert [(e['equipe'], e['issue']) for e in parsed] == [('A', 'but'), ('B', 'arret')]


def test_events_key_and_nested_team_name_are_read():
    raw = _raw({'match': {'home': 'A', 'away': 'B'}, 'events': [
        {'period': 2, 'clock': '1:00', 'team': {'name': 'A', 'id': 9}, 'player': 4, 'type': 'shot', 'result': 'goal'}]})
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)])
    assert not errors and parsed[0]['equipe'] == 'A' and parsed[0]['periode'] == 2


def test_two_values_in_one_field_reject_the_action_never_choose():
    rejects = []
    text = json_to_csv(_raw([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': [3, 5], 'type': 'shot',
                              'result': 'goal'},
                             {'period': 1, 'clock': '4:00', 'team': 'A', 'player': [6], 'type': 'shot',
                              'result': 'goal'}]), rejects)
    assert len(rejects) == 1 and 'plusieurs valeurs pour « player »' in rejects[0]
    assert text.splitlines()[1].split(',')[3] == '6'


def test_unreadable_or_ambiguous_json_is_explained():
    _, parsed, errors, _ = merge_csv_files([('a.json', b'{"events": [1, 2'), ('b.json', _raw({'x': [{'a': 1}], 'y': [{'b': 2}]})),
                                            ('c.json', _raw({'version': 3}))])
    assert not parsed and len(errors) == 3
    assert 'JSON illisible' in errors[0] and 'JSON ambigu' in errors[1] and "sans liste d'actions" in errors[2], errors


def test_csv_is_not_taken_for_json():
    assert not is_json_events(b'periode,chrono\n1,5:00\n') and not is_json_events(b'<xml/>')
