"""P1-274 : sprint codé après d'autres actions de jeu de la même période -> signalé (le sprint ouvre la période)."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _msgs(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return [c for c in ev.compute(rows)['coherence'] if 'sprint codé après' in c]


def test_sprint_after_shot_in_same_period_flagged():
    msgs = _msgs('1,7:30,A,2,tir,arret,jeu_place\n1,6:10,B,5,tir,but,contre_attaque\n1,6:00,B,5,sprint,gagne,\n')
    assert len(msgs) == 1
    assert 'P1 06:00' in msgs[0] and '2 actions de jeu' in msgs[0] and '1re : P1 07:30' in msgs[0]


def test_opening_sprint_timeouts_substitutions_and_tolerance_not_flagged():
    assert not _msgs('1,8:00,A,5,sprint,gagne,\n1,7:40,A,2,tir,but,jeu_place\n'
                     '2,7:58,B,9,entree,,\n2,7:59,A,,temps_mort,,\n2,7:56,B,4,sprint,gagne,\n'
                     '3,7:55,A,3,exclusion,,\n3,7:54,B,6,sprint,gagne,\n')


def test_late_sprint_checked_per_period():
    msgs = _msgs('1,8:00,A,5,sprint,gagne,\n1,3:00,A,2,tir,but,jeu_place\n2,5:00,B,3,perte,,\n2,4:00,A,5,sprint,gagne,\n')
    assert len(msgs) == 1 and 'P2 04:00' in msgs[0] and '1 action de jeu ' in msgs[0]
