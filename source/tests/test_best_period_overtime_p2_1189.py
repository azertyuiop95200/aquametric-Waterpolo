"""P2-1189 : « Meilleure période » comparait une prolongation (3 à 5 min) aux périodes de 8 min : « Meilleure période :
P1, P2, P3 et P4 à égalité » (Prol. 1 sans but) ou « Prol. 1 » (1 but contre 0). Comparaison limitée aux périodes réglementaires."""
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'
REG = ''.join(f'{p},5:00,A,4,tir,but\n{p},4:00,B,7,tir,but\n' for p in (1, 2, 3, 4))


def test_equal_regular_periods_with_scoreless_overtime():
    html, _ = generate_report(HEAD + REG + '5,2:00,A,4,tir,arret\n5,1:00,B,7,tir,arret\n')
    assert 'marque autant dans chaque période réglementaire (1 but)' in html
    assert 'P3 et P4 à égalité' not in html


def test_overtime_goal_not_best_period():
    body = '1,5:00,A,4,tir,but\n1,4:00,A,4,tir,but\n2,5:00,A,4,tir,arret\n3,5:00,A,4,tir,arret\n4,5:00,A,4,tir,arret\n'
    body += ''.join(f'{p},4:00,B,7,tir,but\n' for p in (1, 2, 3)) + '4,4:00,B,7,tir,but\n4,3:00,B,7,tir,but\n'
    body += '5,2:00,A,4,tir,but\n5,1:00,A,4,tir,but\n5,0:30,A,4,tir,but\n'
    html, _ = generate_report(HEAD + body)
    assert 'prolongations, plus courtes, non comparées) : P1 (2 buts)' in html
    assert ': Prol. 1 (3 buts)' not in html


def test_without_overtime_unchanged():
    html, _ = generate_report(HEAD + REG)
    assert 'marque autant dans chaque période (1 but)' in html and 'réglementaire' not in html
