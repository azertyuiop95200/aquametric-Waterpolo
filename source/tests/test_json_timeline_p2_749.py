"""P2-749 : timeline (instances + étiquettes group / text) exportée en JSON lue comme la timeline XML."""
import json

from analytics.app_bridge import merge_csv_files
from analytics.json_events import json_timeline_xml


def _label(group, text):
    return {'group': group, 'text': text}


SHOT = {'code': 'Shot', 'start': 12.4, 'end': 13.1, 'labels': [
    _label('Result', 'Goal'), _label('Player', '7'), _label('Period', '1'), _label('Clock', '5:32'), _label('Team', 'A')]}


def _merge(doc):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(doc).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_json_timeline_is_read_like_the_xml_timeline():
    excl = {'code': 'Exclusion', 'start': 40, 'end': 41, 'team': 'B',
            'labels': [_label('Player', '3'), _label('Period', '1'), _label('Clock', '4:10')]}
    parsed, errors, _ = _merge({'instances': [SHOT, excl]})
    assert not errors
    assert [(e['equipe'], e['type'], e['issue'], e['joueur'], e['video_s']) for e in parsed] == [
        ('A', 'tir', 'but', '7', 12.4), ('B', 'exclusion', '', '3', 40.0)]


def test_two_values_in_one_group_reject_the_action():
    shot = dict(SHOT, labels=SHOT['labels'] + [_label('Result', 'Saved')])
    parsed, errors, _ = _merge([shot])
    assert not parsed and 'plusieurs valeurs pour « Result » (Goal, Saved)' in errors[0]


def test_period_and_clock_never_computed_from_video_time():
    parsed, errors, _ = _merge([{'code': 'Shot', 'start': 3, 'labels': [_label('Result', 'Goal')]}])
    assert not parsed and 'colonnes obligatoires absentes' in errors[0]


def test_ordinary_json_actions_are_not_taken_for_a_timeline():
    assert json_timeline_xml(json.dumps([{'type': 'shot', 'result': 'goal', 'code': 'x'}])) is None
    assert json_timeline_xml(json.dumps([{'code': 'Shot', 'labels': ['Goal']}])) is None
    parsed, errors, _ = _merge([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, 'type': 'shot',
                                 'result': 'goal'}])
    assert not errors and parsed[0]['issue'] == 'but'


def test_label_text_is_escaped_never_parsed_as_xml():
    shot = dict(SHOT, labels=SHOT['labels'] + [_label('Note', '<b>&lob</b>')])
    parsed, errors, _ = _merge([shot])
    assert not errors and parsed[0]['type'] == 'tir'
