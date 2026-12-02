"""Constats du rapport : pas de « meilleure période » inventée en cas d'égalité."""
from analytics import events as ev
from analytics.report import insights

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _ins(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ' '.join(insights(ev.compute(rows)))


def test_tied_best_periods_are_all_named():
    text = _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n3,5:00,A,4,tir,arret\n')
    assert 'P1 et P2 à égalité (1 but chacune)' in text
    assert 'Meilleure période de Équipe A : P1 (' not in text


def test_single_best_period_and_equal_periods():
    assert 'Meilleure période de Équipe A : P2 (2 buts)' in _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n2,5:00,A,4,tir,but\n')
    assert 'marque autant dans chaque période (1 but)' in _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n')
    assert 'Meilleure période de Équipe A' not in _ins('1,7:00,A,4,tir,but\n')
