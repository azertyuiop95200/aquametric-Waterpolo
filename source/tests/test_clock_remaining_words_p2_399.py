"""P2-399 : chrono écrit « 7:00 restant », « reste 7:00 », « 7:00 rest. » ou avec un deux-points pleine chasse « 7：00 »
refusé « illisible ». Le mot ne fait que répéter que le chrono est un temps restant : lu 7:00. Dans une colonne de temps
ÉCOULÉ, le même mot est une contradiction : refusé et expliqué, jamais converti en silence."""
import pytest

from analytics.app_bridge import merge_csv_files
from analytics.events import parse_clock

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'


@pytest.mark.parametrize('raw,sec', [('7:00 restant', 420), ('reste 7:00', 420), ('7:00 rest.', 420),
                                     ('Reste : 6:30', 390), ('7：00', 420), ('6:30 remaining', 390)])
def test_remaining_words_read(raw, sec):
    assert parse_clock(raw) == sec
    _, parsed, errors, _ = merge_csv_files([('f.csv', H + f'1,{raw},A,5,tir,but\n')])
    assert [e['chrono'] for e in parsed] == [sec] and not errors


@pytest.mark.parametrize('raw', ['restant', '7:00 écoulé', '-0:10 restant'])
def test_other_words_still_refused(raw):
    with pytest.raises(ValueError):
        parse_clock(raw)


def test_elapsed_column_marked_remaining_is_refused():
    csv = 'Periode,Temps ecoule,Equipe,Bonnet,Action,Issue\n1,1:00 restant,A,5,tir,but\n1,2:00,B,4,tir,but\n'
    _, parsed, errors, _ = merge_csv_files([('f.csv', csv)])
    assert [e['equipe'] for e in parsed] == ['B']
    assert any('marqué « restant »' in e for e in errors)
