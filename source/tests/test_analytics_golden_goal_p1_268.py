"""P1-268 : prolongations 3-4 (périodes 7-8) en but en or : jouées à égalité seulement, terminées au 1er but."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
REG = ''.join(f'{p},6:00,A,2,tir,but,jeu_place\n{p},5:00,B,3,tir,but,jeu_place\n' for p in (1, 2, 3, 4))
OT = '5,2:00,A,4,tir,arret,jeu_place\n6,2:00,B,4,tir,arret,jeu_place\n'


def _msgs(extra):
    rows, errors = ev.load_events(HEAD + REG + extra)
    assert not errors, errors
    return [c for c in ev.compute(rows)['coherence'] if 'but en or' in c]


def test_valid_golden_goal_not_flagged():
    assert not _msgs(OT + '7,2:30,A,4,tir,arret,jeu_place\n7,1:00,B,5,tir,but,jeu_place\n')


def test_actions_after_golden_goal_flagged():
    msgs = _msgs(OT + '7,2:00,B,5,tir,but,jeu_place\n7,1:00,A,4,tir,but,jeu_place\n')
    assert any('1 action codée après lui' in m for m in msgs)


def test_sudden_death_without_tie_flagged():
    msgs = _msgs('5,2:00,A,4,tir,but,jeu_place\n6,2:00,B,4,tir,arret,jeu_place\n7,1:00,B,5,tir,but,jeu_place\n')
    assert any('5–4' in m for m in msgs)
