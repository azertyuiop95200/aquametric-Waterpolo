"""P2-122 : périodes 5+ affichées « Prol. 1 », « Prol. 2 » (feuilles officielles), pas « P5 », « P6 »."""
from analytics.cli import generate_report
from analytics.events import period_label

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def test_period_label():
    assert [period_label(p) for p in (1, 4, 5, 6)] == ['P1', 'P4', 'Prol. 1', 'Prol. 2']
    assert period_label('x') == 'Px'


def test_report_labels_overtime_periods():
    html, errors = generate_report(HEAD + '1,7:30,A,4,tir,but,\n4,2:00,B,8,tir,but,\n5,2:00,A,9,tir,but,\n'
                                          '6,2:00,B,3,tir,hors_cadre,\n')
    assert not errors
    assert '<th>Prol. 1</th>' in html and '<th>Prol. 2</th>' in html and '<th>P5</th>' not in html
    assert 'Prol. 1 02:00' in html  # liste des buts
