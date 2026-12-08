"""P1-269 : temps morts en prolongation au-delà de la règle World Aquatics (1 pour les prolongations) -> signalé."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
REG = ''.join(f'{p},6:00,A,2,tir,but,jeu_place\n{p},5:00,B,3,tir,but,jeu_place\n' for p in (1, 2, 3, 4))


def _msgs(extra):
    rows, errors = ev.load_events(HEAD + REG + extra)
    assert not errors, errors
    return [c for c in ev.compute(rows)['coherence'] if 'temps morts codés en prolongation' in c]


def test_two_overtime_timeouts_after_two_regular_flagged_firmly():
    msgs = _msgs('1,4:00,A,,temps_mort,,\n3,4:00,A,,temps_mort,,\n'
                 '5,2:00,A,,temps_mort,,\n6,2:00,A,,temps_mort,,\n6,1:00,B,4,tir,arret,jeu_place\n')
    assert len(msgs) == 1 and '2 temps morts codés en prolongation' in msgs[0]
    assert '4 sur le match' in msgs[0]


def test_two_overtime_timeouts_without_regular_ones_flagged_softly():
    msgs = _msgs('5,2:00,A,,temps_mort,,\n6,2:00,A,,temps_mort,,\n6,1:00,B,4,tir,arret,jeu_place\n')
    assert len(msgs) == 1 and 'reportant les temps morts' in msgs[0]


def test_one_overtime_timeout_or_shootout_not_flagged():
    assert not _msgs('1,4:00,A,,temps_mort,,\n3,4:00,A,,temps_mort,,\n5,2:00,A,,temps_mort,,\n'
                     '5,1:00,B,4,tir,arret,jeu_place\n')
    assert not _msgs('')
