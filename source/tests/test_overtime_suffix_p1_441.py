"""P1-441 : « 2OT » / « 1 OT » (2ᵉ / 1ʳᵉ prolongation, feuilles nord-américaines) lus comme « 2°T » (2ᵉ tempo) : buts de
prolongation comptés en 2ᵉ période sans alerte. P2-442 : « Qtr 2 » / « 1st Qtr » rejetés."""
import pytest

from analytics.app_bridge import _period_label, merge_csv_files


@pytest.mark.parametrize('raw,period', [('1OT', '5'), ('2OT', '6'), ('1 OT', '5'), ('2-OT', '6'), ('3ot', '7'),
                                        ('OT2', '6'), ('2nd OT', '6')])
def test_numbered_overtime_suffix(raw, period):
    assert _period_label(raw) == period


@pytest.mark.parametrize('raw,period', [('2°T', '2'), ('2ºT', '2'), ('3° T', '3'), ('1T', '1')])
def test_tempo_with_degree_sign_unchanged(raw, period):
    assert _period_label(raw) == period


@pytest.mark.parametrize('raw,period', [('Qtr 2', '2'), ('1st Qtr', '1'), ('2nd Qtr.', '2'), ('QTR3', '3'),
                                        ('4th qtr', '4')])
def test_qtr_abbreviation(raw, period):
    assert _period_label(raw) == period


def test_overtime_goals_not_counted_in_second_period():
    csv = 'Period,Chrono,Team,Cap,Action,Result\n2,3:00,A,5,shot,goal\n2OT,1:00,B,4,shot,goal\n'
    text, _, errors, _ = merge_csv_files([('box.csv', csv)])
    assert not errors
    assert [line.split(',')[0] for line in text.strip().splitlines()[1:]] == ['2', '6']
