"""P1-758 : deux bonnets dans une case joueuse / passeuse / gardienne : jamais une joueuse « 7/8 » inventée."""
from analytics.app_bridge import merge_csv_files

HEADER = 'periode,chrono,equipe,joueur,type,issue,passe decisive,gardien'


def _read(row):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.csv', f'{HEADER}\n{row}\n'.encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_two_shooters_keep_the_goal_without_inventing_a_player():
    for cell in ('7/8', '"7, 8"', '7 & 8', '7 et 8'):
        parsed, errors, conflicts = _read(f'1,5:00,A,{cell},tir,but,,')
        assert not errors and parsed[0]['issue'] == 'but' and parsed[0]['joueur'] == '', cell
        assert 'deux bonnets' in parsed[0]['note']
        assert any('2 bonnets / case' in c for c in conflicts)


def test_two_passers_or_keepers_are_never_credited():
    parsed, errors, _ = _read('1,5:00,A,7,tir,but,"8, 9",')
    assert not errors and parsed[0]['joueur'] == '7' and parsed[0]['joueur2'] == ''
    parsed, errors, _ = _read('1,5:00,A,7,tir,arret,,1/13')
    assert not errors and parsed[0]['gardienne'] == '' and 'gardienne non attribuée' in parsed[0]['note']


def test_single_caps_and_cap_name_cells_are_unchanged():
    parsed, errors, conflicts = _read('1,5:00,A,7 Dupont,tir,but,8,1')
    assert not errors and (parsed[0]['joueur'], parsed[0]['joueur2'], parsed[0]['gardienne']) == ('7', '8', '1')
    assert not any('bonnets' in c for c in conflicts)
