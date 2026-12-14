"""P1-393 : marque de capitaine / gardienne collée au bonnet (« 7 (C) », « 7C », « 7* », « 1 (GK) ») : la capitaine
restait une joueuse distincte de « 7 » — ses stats coupées en deux lignes, sans avertissement."""
import pytest

from analytics.app_bridge import _cap_label, merge_csv_files, split_cap_name

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue,Gardienne\n'


@pytest.mark.parametrize('raw,cap', [('7 (C)', '7'), ('7C', '7'), ('7 c', '7'), ('7*', '7'), ('1 (GK)', '1'),
                                     ('13 (G)', '13'), ('#7 (Cap.)', '7'), ('07 (C)', '7')])
def test_role_mark_is_dropped_from_cap(raw, cap):
    assert _cap_label(raw) == cap


def test_name_is_kept_with_role_mark():
    assert split_cap_name('Dupont (7) (C)') == ('7', 'Dupont')
    assert split_cap_name('7 Dupont (C)') == ('7', 'Dupont')


@pytest.mark.parametrize('raw', ['Marc', 'Dupont C', '(C)', 'C', '12 Clara'])
def test_other_values_unchanged(raw):
    assert _cap_label(raw) == ({'12 Clara': '12'}.get(raw, raw))


def test_captain_rows_are_the_same_player():
    csv = H + '1,7:00,A,7 (C),tir,but,1 (GK)\n1,6:00,A,7,tir,arret,1\n1,5:00,A,7C,tir,but,1\n'
    text, _, errors, _ = merge_csv_files([('f.csv', csv)])
    assert not errors
    rows = [line.split(',') for line in text.strip().splitlines()[1:]]
    assert {r[3] for r in rows} == {'7'}
    assert 'gardienne' in text.splitlines()[0]
    g = text.splitlines()[0].split(',').index('gardienne')
    assert {r[g] for r in rows} == {'1'}
