"""P2-764 : bonnet écrit entre parenthèses / crochets (« (7) », « [#7] ») : même joueuse que « 7 »."""
from analytics.app_bridge import _cap_label, merge_csv_files


def test_bracketed_caps_are_caps():
    for cell in ('(7)', '( 7 )', '[7]', '[#7]', '(N°7)', '(07)'):
        assert _cap_label(cell) == '7', cell


def test_bracketed_text_is_kept():
    for cell in ('(Dupont)', '(C)', '(7/8)'):
        assert _cap_label(cell) == cell, cell


def test_import_merges_bracketed_cap_with_plain_cap():
    text = b'periode,chrono,equipe,joueur,type,issue\n1,7:00,A,(7),tir,but\n1,6:00,A,7,tir,arret\n'
    _, parsed, errors, _ = merge_csv_files([('m.csv', text)])
    assert not errors and [p['joueur'] for p in parsed] == ['7', '7']


def test_bracketed_cap_before_a_name():
    from analytics.app_bridge import split_cap_name
    for cell in ('(7) Dupont', '[7] Dupont', '(#7) Dupont'):
        assert split_cap_name(cell) == ('7', 'Dupont'), cell
        assert _cap_label(cell) == '7', cell
