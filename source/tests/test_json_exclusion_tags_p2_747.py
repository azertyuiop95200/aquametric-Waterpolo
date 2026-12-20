"""P2-747 : étiquettes JSON de nature d'exclusion (« Brutality », « Definitive », « EWS », « Offensive ») lues."""
import json

from analytics.app_bridge import merge_csv_files


def _read(tags):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, 'tags': tags}]).encode()
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)])
    return [(e['type'], e['note']) for e in parsed], errors


def test_exclusion_brutality_counts_exclusion_and_penalty():
    rows, errors = _read(['Exclusion', 'Brutality'])
    assert not errors and sorted(t for t, _ in rows) == ['exclusion', 'penalty_concede']


def test_exclusion_nature_tags_are_noted():
    assert _read(['Exclusion', 'Definitive']) == ([('exclusion', 'exclusion définitive')], [])
    assert _read(['Exclusion', 'EWS']) == ([('exclusion', 'exclusion avec remplacement')], [])
    assert _read(['Foul', 'Offensive']) == ([('perte', 'faute offensive')], [])


def test_nature_tag_on_a_shot_is_still_refused():
    rows, errors = _read(['Shot', 'Definitive'])
    assert not rows and "issue de tir inconnue 'definitive'" in errors[0]


def test_nature_tag_alone_never_makes_up_a_type():
    rows, errors = _read(['Offensive', '6v5'])
    assert not rows and errors
