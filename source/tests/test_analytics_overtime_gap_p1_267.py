"""P1-267 : prolongation codée alors qu'une prolongation précédente n'a aucun événement -> signalé."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
REG = ''.join(f'{p},6:00,A,2,tir,but,jeu_place\n{p},5:00,B,3,tir,but,jeu_place\n' for p in (1, 2, 3, 4))


def _msgs(extra):
    rows, errors = ev.load_events(HEAD + REG + extra)
    assert not errors, errors
    return [c for c in ev.compute(rows)['coherence'] if 'sans aucun événement codé — une prolongation' in c]


def test_overtime_gap_flagged():
    msgs = _msgs('7,2:00,A,4,tir,but,jeu_place\n')
    assert msgs and 'Prolongation 3' in msgs[0] and 'Prol. 1, Prol. 2' in msgs[0]


def test_consecutive_overtimes_not_flagged():
    assert not _msgs('5,2:00,A,4,tir,arret,jeu_place\n6,2:00,B,4,tir,arret,jeu_place\n7,1:00,A,4,tir,but,jeu_place\n')
    assert not _msgs('5,2:00,A,4,tir,but,jeu_place\n')
    assert not _msgs('')
