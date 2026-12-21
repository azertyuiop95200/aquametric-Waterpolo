"""P2-769 : « Joueuse 7 », « Player 7 », « Gardienne 1 » = le bonnet, pas une joueuse à part ni un nom."""
from analytics.app_bridge import _cap_label, merge_csv_files, split_cap_name


def test_role_word_before_cap_is_the_cap():
    for cell, cap in (('Joueuse 7', '7'), ('Joueur n°7', '7'), ('Player 7', '7'), ('Player #7', '7'), ('joueuse7', '7'),
                      ('Gardienne 1', '1'), ('Goalkeeper 13', '13')):
        assert _cap_label(cell) == cap, cell
        assert split_cap_name(cell) == (cap, ''), cell


def test_names_unchanged():
    for cell in ('Joueuse', 'Dupont 7', 'Dupont', 'Player'):
        assert _cap_label(cell) == cell, cell


def test_import_merges_role_word_cap_with_plain_cap():
    text = b'periode,chrono,equipe,joueur,gardien,type,issue\n1,7:00,A,Joueuse 7,Gardienne 1,tir,but\n1,6:00,A,7,1,tir,arret\n'
    _, parsed, errors, _ = merge_csv_files([('m.csv', text)])
    assert not errors and [p['joueur'] for p in parsed] == ['7', '7'] and [p['gardienne'] for p in parsed] == ['1', '1']
    assert [p['nom'] for p in parsed] == ['', '']


def test_name_column_repeating_role_word_cap_is_not_a_name():
    text = b'periode,chrono,equipe,bonnet,nom,type,issue\n1,7:00,A,7,Joueuse 7,tir,but\n'
    _, parsed, errors, _ = merge_csv_files([('m.csv', text)])
    assert not errors and parsed[0]['joueur'] == '7' and parsed[0]['nom'] == ''
