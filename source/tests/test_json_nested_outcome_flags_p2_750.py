"""P2-750 : drapeaux d'issue rangés sous la clé d'issue (« result: {goal: true} ») lus comme au premier niveau."""
import json

from analytics.app_bridge import merge_csv_files


def _read(**action):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, **action}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    return [(e['type'], e['issue']) for e in parsed], errors, conflicts


def test_nested_goal_flag_gives_the_goal():
    assert _read(type='shot', result={'goal': True})[:2] == ([('tir', 'but')], [])


def test_nested_flag_contradicting_the_named_outcome_rejects():
    rows, errors, _ = _read(type='shot', result={'name': 'Saved', 'goal': True})
    assert not rows and 'contredite par « result goal: true »' in errors[0]


def test_nested_won_on_a_turnover_is_refused():
    rows, errors, _ = _read(type='turnover', result={'won': True})
    assert not rows and 'récupéré par elle' in errors[0]


def test_flag_under_another_key_is_not_read():
    rows, errors, conflicts = _read(type='shot', result='goal', **{'player info': {'won': True}})
    assert rows == [('tir', 'but')] and any('player info won' in c for c in conflicts)
