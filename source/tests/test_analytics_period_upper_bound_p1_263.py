"""Période hors limites (« 99 ») rejetée à l'import et au codage, au lieu de 94 prolongations « non codées » (P1-263)."""
from analytics.app_bridge import merge_csv_files
from analytics.cli import generate_report

HEAD = "periode,chrono,equipe,joueur,type,issue\n"


def test_period_above_limit_rejected_with_clear_message():
    _, parsed, errors, _ = merge_csv_files([("m.csv", HEAD + "1,5:00,A,5,tir,but\n99,5:00,A,5,tir,but\n10,4:00,B,3,tir,but\n")])
    assert [(e['periode'], e['equipe']) for e in parsed] == [(1, 'A')]
    assert len(errors) == 2 and all('hors limites' in x for x in errors), errors


def test_overtime_and_shootout_periods_still_accepted():
    _, parsed, errors, _ = merge_csv_files([("m.csv", HEAD + "5,2:00,A,5,tir,but\n8,1:00,B,3,tir,but\nTAB,,A,4,tir,but\n")])
    assert not errors, errors
    assert sorted(e['periode'] for e in parsed) == [5, 8, 9]


def test_report_no_longer_lists_dozens_of_uncoded_overtimes():
    text, _, _, _ = merge_csv_files([("m.csv", HEAD + "1,5:00,A,5,tir,but\n99,5:00,A,5,tir,but\n")])
    html, _ = generate_report(text)
    assert 'Prol. 95' not in html and 'Prol. 94' not in html
