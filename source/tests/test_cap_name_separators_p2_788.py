"""P2-788 : « 7, Dupont » / « 7 | Dupont » (virgule, barre), « Dupont, Marie (7) » et « 7 Dupont GK » (marque de gardienne
après le nom) = bonnet 7 nommé, comme « 7 - Dupont » (P1-153). Avant : joueuse à part, ou nom « Dupont GK »."""
from analytics.app_bridge import merge_csv_files, split_cap_name


def test_more_separators_and_trailing_goalie_mark():
    assert split_cap_name('7, Dupont') == ('7', 'Dupont')
    assert split_cap_name('7 | Dupont') == ('7', 'Dupont')
    assert split_cap_name('Dupont, Marie (7)') == ('7', 'Dupont, Marie')
    assert split_cap_name('13 Dupont GK') == ('13', 'Dupont')
    assert split_cap_name('1 Martin Goalie') == ('1', 'Martin')


def test_unchanged_spellings():
    assert split_cap_name('Dupont, 7') == ('Dupont, 7', '')  # nom puis nombre : jamais deviné ici (P2-771)
    assert split_cap_name('7,5') == ('7,5', '')
    assert split_cap_name('7 Gardienne') == ('7', '')


def test_semicolon_file_merges_comma_cell_with_cap():
    text = ("periode;chrono;equipe;joueur;type;issue\n1;7:00;A;7, Dupont;tir;but\n1;6:00;A;7 Dupont GK;tir;arret\n"
            "1;5:00;A;7;tir;but\n")
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.csv', text.encode())], conflicts=conflicts)
    assert not errors and [r['joueur'] for r in rows] == ['7', '7', '7']
    assert rows[0]['nom'] == rows[1]['nom'] == 'Dupont'
    assert not any('Dupont GK' in c for c in conflicts)
