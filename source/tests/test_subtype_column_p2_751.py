"""P2-751 : colonne « Sous-type » / « Subtype » / « Qualifier » lue (situation, issue / nature, sinon note)."""
import json

from analytics.app_bridge import merge_csv_files


def _json(**action):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, **action}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    return parsed, errors, conflicts


def test_penalty_subtype_makes_a_penalty_goal():
    parsed, errors, conflicts = _json(type='Shot', subtype='Penalty', result='Goal')
    assert not errors and not conflicts
    assert [(e['type'], e['issue'], e['situation']) for e in parsed] == [('tir', 'but', 'penalty')]


def test_brutality_subtype_counts_exclusion_and_penalty():
    parsed, errors, _ = _json(type='Exclusion', subtype='Brutality')
    assert not errors and sorted(e['type'] for e in parsed) == ['exclusion', 'penalty_concede']


def test_subtype_contradicting_the_written_issue_or_situation_rejects():
    parsed, errors, _ = _json(type='Shot', subtype='Saved', result='Goal')
    assert not parsed and 'contradictoires (« Goal » / « Saved »)' in errors[0]
    parsed, errors, _ = _json(type='Shot', subtype='Power play', situation='even', result='goal')
    assert not parsed and 'contradictoires' in errors[0]


def test_unknown_subtype_is_kept_in_the_note_not_lost():
    parsed, errors, conflicts = _json(type='Shot', subType='Lob', result='Saved')
    assert not errors and not conflicts and parsed[0]['note'] == 'Lob' and parsed[0]['issue'] == 'arret'


def test_csv_sous_type_column_is_read():
    text = 'periode,chrono,equipe,joueur,type,issue,Sous-type\n1,5:00,A,7,tir,but,contre-attaque\n'
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())])
    assert not errors and parsed[0]['situation'] == 'contre_attaque'
