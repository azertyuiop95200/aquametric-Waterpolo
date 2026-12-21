"""P1-746 : faute / exclusion en situation « penalty » : refusée avec la raison (penalty jamais perdu en silence)."""
import json

from analytics.app_bridge import merge_csv_files

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _rows(text):
    _, parsed, errors, _ = merge_csv_files([('m.csv', (HEAD + text).encode())])
    return parsed, errors


def test_exclusion_in_penalty_situation_is_refused_with_the_reason():
    parsed, errors = _rows('1,5:00,A,7,exclusion,,penalty\n')
    assert not parsed and 'exclusion ET penalty concédé' in errors[0]


def test_foul_in_penalty_situation_is_refused_with_the_reason():
    parsed, errors = _rows('1,5:00,A,7,faute,,penalty\n')
    assert not parsed and 'penalty concédé, ou faute ordinaire' in errors[0]


def test_json_tags_exclusion_penalty_are_refused():
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, 'tags': ['Exclusion', 'Penalty']}])
    _, parsed, errors, _ = merge_csv_files([('m.json', raw.encode())])
    assert not parsed and 'exclusion en situation « penalty »' in errors[0]


def test_explicit_exclusion_plus_penalty_still_counts_both():
    parsed, errors = _rows('1,5:00,A,7,exclusion + penalty,,penalty\n')
    assert not errors and sorted(e['type'] for e in parsed) == ['exclusion', 'penalty_concede']


def test_exclusion_in_other_situations_unchanged():
    parsed, errors = _rows('1,5:00,A,7,exclusion,,superiorite\n1,4:00,A,7,faute,,\n')
    assert not errors and [e['type'] for e in parsed] == ['exclusion', 'faute']
