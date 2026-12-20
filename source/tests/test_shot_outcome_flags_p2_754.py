"""P2-754 : drapeaux d'issue propres au tir (saved / blocked / hitPost / offTarget / onTarget)."""
import json

from analytics.app_bridge import merge_csv_files


def _read(**action):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, **action}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    return [(e['type'], e['issue']) for e in parsed], errors, conflicts


def test_true_flag_gives_the_shot_issue():
    assert _read(type='shot', saved=True)[0] == [('tir', 'arret')]
    assert _read(type='shot', blocked=True)[0] == [('tir', 'contre')]
    assert _read(type='shot', hitPost=True)[0] == [('tir', 'poteau')]
    assert _read(type='shot', isOffTarget=True)[0] == [('tir', 'hors_cadre')]


def test_written_issue_contradicted_by_a_flag_is_rejected():
    rows, errors, _ = _read(type='shot', result='goal', saved=True)
    assert rows == [] and 'contredite' in errors[0]
    rows, errors, _ = _read(type='goal', blocked=True)
    assert rows == [] and 'contredite' in errors[0]
    rows, errors, _ = _read(type='shot', result='saved', saved=False)
    assert rows == [] and 'contredite' in errors[0]
    rows, errors, _ = _read(type='shot', goal=True, saved=True)
    assert rows == [] and 'contradictoires' in errors[0]


def test_on_target_only_checks_never_guesses():
    assert _read(type='shot', result='saved', onTarget=True)[0] == [('tir', 'arret')]
    rows, errors, _ = _read(type='shot', result='goal', onTarget=False)
    assert rows == [] and 'contredite' in errors[0]
    rows, errors, _ = _read(type='shot', result='wide', onTarget=True)
    assert rows == [] and 'contredite' in errors[0]
    rows, errors, _ = _read(type='shot', onTarget=True)
    assert rows == [] and 'manquante' in errors[0]


def test_false_flag_never_guesses_and_other_types_list_the_column():
    rows, errors, _ = _read(type='shot', result='goal', saved=False)
    assert rows == [('tir', 'but')] and not errors
    rows, _, conflicts = _read(type='foul', saved=True)
    assert rows == [('faute', '')] and any('« saved »' in c for c in conflicts)


def test_csv_zero_one_column():
    raw = 'periode,chrono,equipe,joueur,type,blocked\n1,5:00,A,7,tir,1\n1,4:00,A,8,tir but,0\n'.encode()
    _, parsed, errors, _ = merge_csv_files([('m.csv', raw)], conflicts=[])
    assert not errors and [(p['type'], p['issue']) for p in parsed] == [('tir', 'contre'), ('tir', 'but')]
