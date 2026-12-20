"""P2-791 : « Cap #7 », « Bonnet n°7 », « Cap. 7 », « GK: 1 », « Gardienne : 1 » = bonnet (avant : joueuse 7 NOMMÉE « Cap » /
« Bonnet », ou joueuse à part) ; « Joueuse 7 Dupont », « Player #7 Dupont », « Nr. 7 Dupont » = bonnet 7 nommé Dupont."""
from analytics.app_bridge import merge_csv_files, split_cap_name


def test_prefix_words_with_marks_are_the_cap():
    for raw, cap in (('Cap #7', '7'), ('Bonnet n°7', '7'), ('Cap. 7', '7'), ('GK: 1', '1'), ('Gardienne : 1', '1'),
                     ('Cap7', '7'), ('Num. 7', '7')):
        assert split_cap_name(raw) == (cap, ''), raw


def test_prefix_words_before_cap_and_name():
    assert split_cap_name('Joueuse 7 Dupont') == ('7', 'Dupont')
    assert split_cap_name('Player #7 Dupont') == ('7', 'Dupont')
    assert split_cap_name('Nr. 7 Dupont') == ('7', 'Dupont')


def test_names_starting_like_prefixes_unchanged():
    for raw in ('Captain 7', 'Capucine 7', 'Bonnie 7', 'Noé 7', 'Nora'):
        assert split_cap_name(raw) == (raw, ''), raw


def test_cap_word_cell_merges_without_name():
    text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,Cap #7,tir,but\n1,6:00,A,7 Dupont,tir,arret\n"
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.csv', text.encode())], conflicts=conflicts)
    assert not errors and [r['joueur'] for r in rows] == ['7', '7']
    assert not any('Cap' in c for c in conflicts)
