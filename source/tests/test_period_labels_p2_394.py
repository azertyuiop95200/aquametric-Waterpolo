"""P2-394 : périodes « 1T » / « 2°T », chiffres romains « I »…« IV », « 1re prolongation » : refusées (« periode
illisible ») alors que sans ambiguïté. Les écritures ambiguës restent refusées."""
import pytest

from analytics.app_bridge import _period_label, merge_csv_files


@pytest.mark.parametrize('raw,period', [('1T', '1'), ('2°T', '2'), ('3° T', '3'), ('I', '1'), ('II', '2'), ('III', '3'),
                                        ('IV', '4'), ('iv.', '4'), ('III quarter', '3'), ('1er prolongation', '5'),
                                        ('1ère prolongation', '5'), ('2e prolongation', '6'), ('2nd OT', '6')])
def test_unambiguous_labels_are_read(raw, period):
    assert _period_label(raw) == period


@pytest.mark.parametrize('raw', ['5T', 'V', '1st half', 'Ia', '1T1'])
def test_ambiguous_labels_still_refused(raw):
    assert _period_label(raw) == raw


def test_roman_periods_in_a_file():
    csv = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\nI,7:00,A,5,tir,but\nII,6:00,B,4,tir,but\n1T,5:00,A,5,tir,arret\n'
    text, _, errors, _ = merge_csv_files([('f.csv', csv)])
    assert not errors
    assert [line.split(',')[0] for line in text.strip().splitlines()[1:]] == ['1', '2', '1']
