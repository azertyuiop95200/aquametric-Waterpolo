"""P1-759 : colonne receveuse secondaire (passeuse ET receveuse dans le fichier) remplie de drapeaux : jamais une
receveuse « oui » / « non » inventée dans le réseau de passes."""
from analytics.app_bridge import merge_csv_files


def _csv(values):
    lines = ['periode,chrono,equipe,joueur,type,issue,passeuse,receveuse', '1,6:00,A,7,tir,but,8,']
    lines += [f'1,{5 - i}:00,A,7,passe,reussie,,{v}' for i, v in enumerate(values)]
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join(lines).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_flag_words_are_never_a_receiver():
    for word in ('oui', 'non', 'yes', 'false', 'x', '✓'):
        parsed, errors, conflicts = _csv([word])
        assert not errors and parsed[1]['joueur2'] == '', word
        assert parsed[0]['joueur2'] == '8', word  # passeuse décisive du tir intacte
        assert any('receveuse' in c and 'joueuse' in c for c in conflicts), word


def test_true_flag_is_noted_without_crediting_anyone():
    parsed, _, _ = _csv(['oui', 'non'])
    assert 'receveuse signalée' in parsed[1]['note']
    assert 'receveuse' not in (parsed[2].get('note') or '')


def test_caps_and_names_are_still_read():
    parsed, errors, conflicts = _csv(['9', '1', 'Durand'])
    assert not errors and [p['joueur2'] for p in parsed[1:]][:2] == ['9', '1']
    assert not any('joueuse' in c for c in conflicts)


def test_zero_one_column_is_a_flag_column():
    parsed, _, _ = _csv(['1', '0'])
    assert [p['joueur2'] for p in parsed[1:]] == ['', '']
