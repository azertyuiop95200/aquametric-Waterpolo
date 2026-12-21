"""P1-756 : colonne gardienne remplie de drapeaux (oui / non) : jamais une gardienne créditée."""
from analytics.app_bridge import merge_csv_files


def _csv(values):
    lines = ['periode,chrono,equipe,joueur,type,issue,gardien']
    lines += [f'1,{5 - i}:00,A,7,tir,arret,{v}' for i, v in enumerate(values)]
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join(lines).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_yes_no_words_are_never_a_goalkeeper():
    for word in ('oui', 'non', 'yes', 'true', 'x'):
        parsed, errors, conflicts = _csv([word])
        assert not errors and parsed[0]['issue'] == 'arret' and parsed[0]['gardienne'] == '', word
        assert any('gardien' in c and 'gardienne' in c for c in conflicts), word


def test_caps_and_names_are_still_read_including_cap_one_and_zero_one_columns():
    parsed, errors, conflicts = _csv(['1', '13', 'Martin'])
    assert not errors and [p['gardienne'] for p in parsed][:2] == ['1', '13']
    assert not any('≠ gardienne' in c for c in conflicts)
    parsed, _, _ = _csv(['1', '0'])
    assert parsed[0]['gardienne'] == '1'
