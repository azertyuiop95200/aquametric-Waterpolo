"""P2-1218 : codage arrêté à la mi-temps (P3, P4 sans action) : « Meilleure période » / « marque autant dans chaque
période » suivis d'une réserve disant que seules les périodes codées sont comparées."""
from analytics import events as ev
from analytics.report import insights

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _ins(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ' '.join(insights(ev.compute(rows)))


def test_best_period_reserve_when_coding_stops_at_half_time():
    text = _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n2,5:00,A,4,tir,but\n1,4:00,B,5,tir,but\n2,4:00,B,5,tir,but\n')
    assert "Meilleure période d'Équipe A : P2 (2 buts)" in text
    assert 'Périodes P3, P4 sans aucune action codée : meilleure période et régularité ci-dessus ne comparent que les périodes codées' in text
    assert text.count('sans aucune action codée') == 1


def test_no_reserve_on_full_match_or_without_best_period():
    full = _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n3,5:00,A,4,tir,but\n4,5:00,A,4,tir,but\n')
    assert 'marque autant dans chaque période (1 but)' in full and 'sans aucune action codée' not in full
    one = _ins('1,7:00,A,4,tir,but\n')
    assert 'Meilleure période' not in one and 'sans aucune action codée' not in one


def test_gap_before_last_period_keeps_p1_132_wording_only():
    text = _ins('1,7:00,A,5,tir,but\n3,6:00,A,4,tir,but\n4,5:00,A,4,tir,but\n')
    assert 'chaque période codée' in text and 'sans aucune action codée' not in text
