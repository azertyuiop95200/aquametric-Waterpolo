"""P2-446 : « Quarter Four » / « Period two » (rang cardinal anglais), « Q IV » / « Quarter III » (chiffre romain après le
mot), « 4° » (ordinal italien seul), « Prolong. 1 » rejetés alors que « Fourth quarter », « IV », « 3º », « Prol. » sont lus."""
import pytest

from analytics.app_bridge import _period_label, merge_csv_files


@pytest.mark.parametrize('raw,period', [('Quarter Four', '4'), ('Period two', '2'), ('QTR ONE', '1'), ('Q IV', '4'),
                                        ('Quarter III', '3'), ('4°', '4'), ('4 °', '4'), ('1°', '1'),
                                        ('Prolong. 1', '5'), ('Prolong 2', '6')])
def test_read(raw, period):
    assert _period_label(raw) == period


@pytest.mark.parametrize('raw', ['5°', 'Q five', 'Half 2', '1/4'])
def test_ambiguous_or_out_of_range_unchanged(raw):
    assert _period_label(raw) == raw


def test_goals_land_in_fourth_period():
    csv = 'Period;Clock;Team;Cap;Event\nQuarter Four;1:00;A;5;Goal\nQ IV;0:50;B;3;Goal\n4°;0:40;A;5;Goal\n'
    text, _, errors, _ = merge_csv_files([('x.csv', csv)])
    assert not errors
    assert [line.split(',')[0] for line in text.strip().splitlines()[1:]] == ['4', '4', '4']
