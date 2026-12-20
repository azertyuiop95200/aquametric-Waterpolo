"""P1-753 : colonne passeuse remplie de drapeaux (oui / non, true, x) : jamais une passeuse créditée."""
import json

from analytics.app_bridge import merge_csv_files


def _csv(values, header='passe decisive'):
    lines = [f'periode,chrono,equipe,joueur,type,issue,{header}']
    lines += [f'1,{5 - i}:00,A,7,tir,but,{v}' for i, v in enumerate(values)]
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join(lines).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_yes_no_words_are_never_a_passer():
    for word in ('oui', 'non', 'yes', 'no', 'true', 'false', 'x', '✓'):
        parsed, errors, conflicts = _csv([word])
        assert not errors and parsed[0]['joueur2'] == '', word
        assert any('passe decisive' in c and 'joueuse' in c for c in conflicts), word


def test_true_flag_is_kept_in_the_note_without_crediting_anyone():
    parsed, _, _ = _csv(['oui', 'non'])
    assert 'passe décisive signalée' in parsed[0]['note']
    assert 'passe décisive' not in (parsed[1].get('note') or '')


def test_caps_and_names_are_still_read():
    parsed, errors, conflicts = _csv(['8', '1', 'Durand'])
    assert not errors and [p['joueur2'] for p in parsed][:2] == ['8', '1']
    assert not any('joueuse' in c for c in conflicts)


def test_zero_one_column_is_a_flag_column_but_one_alone_stays_a_cap():
    parsed, _, _ = _csv(['1', '0'])
    assert [p['joueur2'] for p in parsed] == ['', '']
    parsed, _, _ = _csv(['1'])
    assert parsed[0]['joueur2'] == '1'


def test_json_boolean_assist_is_not_a_passer():
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, 'type': 'shot', 'result': 'goal',
                       'assist': True},
                      {'period': 1, 'clock': '4:00', 'team': 'A', 'player': 9, 'type': 'shot', 'result': 'goal',
                       'assist': 8}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    assert not errors and [p['joueur2'] for p in parsed] == ['', '8']
    assert 'passeuse non notée' in parsed[0]['note']
