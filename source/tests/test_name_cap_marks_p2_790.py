"""P2-790 : « Dupont #07 » (avant : nom « Dupont #0 »), « Dupont (n°7) » (avant : nom « Dupont (n° »), « Dupont n°7 »,
« Dupont No.7 », « Dupont [7] », « 7 (Dupont) », « 7 M. Dupont » = bonnet 7 nommé. « Bruno 7 » / « Juno 7 » (pas une
marque « no ») et « 7 D. » (nom d'une lettre) inchangés."""
from analytics.app_bridge import merge_csv_files, split_cap_name


def test_name_is_cut_before_the_cap_mark():
    assert split_cap_name('Dupont #07') == ('7', 'Dupont')
    assert split_cap_name('Dupont (n°7)') == ('7', 'Dupont')
    assert split_cap_name('Dupont n°7') == ('7', 'Dupont')
    assert split_cap_name('Dupont No.7') == ('7', 'Dupont')
    assert split_cap_name('Dupont [7]') == ('7', 'Dupont')


def test_cap_then_bracketed_name_or_initial():
    assert split_cap_name('7 (Dupont)') == ('7', 'Dupont')
    assert split_cap_name('#7 [Dupont]') == ('7', 'Dupont')
    assert split_cap_name('7 M. Dupont') == ('7', 'M. Dupont')
    assert split_cap_name('7 (C)') == ('7', '')


def test_unchanged_spellings():
    assert split_cap_name('Bruno 7') == ('Bruno 7', '')
    assert split_cap_name('Juno 7') == ('Juno 7', '')
    assert split_cap_name('7 D.') == ('7 D.', '')


def test_hash_zero_name_merges_with_cap_name():
    text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,Dupont #07,tir,but\n1,6:00,A,7 Dupont,tir,arret\n"
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.csv', text.encode())], conflicts=conflicts)
    assert not errors and [r['joueur'] for r in rows] == ['7', '7']
    assert [r['nom'] for r in rows] == ['Dupont', 'Dupont'] and not any('#0' in c for c in conflicts)
