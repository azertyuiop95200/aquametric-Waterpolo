"""P1-392 : chrono « -0:10 » lu 0:10 (int('-0') == 0 : signe perdu), compté sans avertissement à 7:50 de jeu."""
import pytest

from analytics.app_bridge import merge_csv_files
from analytics.events import parse_clock

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'


@pytest.mark.parametrize('raw', ['-0:10', '-0:05,3', '-5', '−0:10', '-1:10'])
def test_negative_clock_is_refused(raw):
    with pytest.raises(ValueError, match='négatif'):
        parse_clock(raw)


def test_negative_clock_row_is_rejected_and_named():
    text, _, errors, _ = merge_csv_files([('f.csv', H + '1,-0:10,A,5,tir,but\n1,6:00,B,4,tir,but\n')])
    assert len(text.strip().splitlines()) == 2  # en-tête + la seule ligne valide
    assert any('ligne 2' in e and '-0:10' in e and 'négatif' in e for e in errors)


def test_regular_clocks_unchanged():
    assert parse_clock('7:30') == 450 and parse_clock('0:05,3') == pytest.approx(5.3) and parse_clock('0') == 0
