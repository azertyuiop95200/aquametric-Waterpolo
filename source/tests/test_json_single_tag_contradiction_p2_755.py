"""P2-755 : étiquette seule qui contredit l'issue écrite -> refus ; qui la répète -> rien à signaler."""
import json

from analytics.app_bridge import merge_csv_files


def _read(**action):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, **action}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    return [(e['type'], e['issue']) for e in parsed], errors, conflicts


def test_tag_contradicting_the_written_issue_is_rejected():
    rows, errors, _ = _read(type='shot', result='saved', tags=['Goal'])
    assert rows == [] and 'contredit' in errors[0] and '« saved »' in errors[0]
    rows, errors, _ = _read(type='duel', result='lost', tags=['Won'])
    assert rows == [] and 'contredit' in errors[0]


def test_tag_repeating_the_written_issue_is_silent():
    rows, errors, conflicts = _read(type='shot', result='saved', tags=['Saved'])
    assert rows == [('tir', 'arret')] and not errors and not any('« tags »' in c for c in conflicts)


def test_non_issue_tags_keep_the_previous_behaviour():
    rows, errors, conflicts = _read(type='pass', result='complete', tags=['Shot'])
    assert rows == [('passe', 'reussie')] and not errors and any('« tags »' in c for c in conflicts)
    rows, errors, _ = _read(type='shot', result='goal', tags=['Penalty'])
    assert rows == [('tir', 'but')] and not errors
