"""P2-789 : marque de rôle AVANT le bonnet ou ENTRE bonnet et nom (« (C) 7 Dupont », « GK 1 », « 1 (GK) Dupont ») = bonnet,
comme « 7 (C) » (P1-393). Sans bonnet (« GK Dupont », « (C) Dupont »), rien n'est retiré."""
from analytics.app_bridge import merge_csv_files, split_cap_name


def test_leading_and_middle_marks_are_dropped():
    assert split_cap_name('(C) 7 Dupont') == ('7', 'Dupont')
    assert split_cap_name('GK 1') == ('1', '')
    assert split_cap_name('(GK) 13') == ('13', '')
    assert split_cap_name('1 (GK) Dupont') == ('1', 'Dupont')
    assert split_cap_name('1A (GK) Dupont') == ('1A', 'Dupont')


def test_marks_without_cap_unchanged():
    assert split_cap_name('GK Dupont') == ('GK Dupont', '')
    assert split_cap_name('(C) Dupont') == ('(C) Dupont', '')


def test_goalie_column_with_leading_mark_merges():
    text = ("periode,chrono,equipe,joueur,type,issue,gardienne\n1,7:00,A,(C) 7 Dupont,tir,arret,GK 1\n"
            "1,6:00,A,7,tir,arret,1\n")
    _, rows, errors, _ = merge_csv_files([('m.csv', text.encode())])
    assert not errors
    assert [r['joueur'] for r in rows] == ['7', '7'] and [r['gardienne'] for r in rows] == ['1', '1']
