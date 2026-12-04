"""P1-56 : action d'une joueuse pendant ses 20 s d'exclusion signalée (sauf but / changement de possession entre)."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _msgs(lines):
    rows, errors = ev.load_events(HEAD + '\n'.join(lines) + '\n')
    assert not errors, errors
    return [c for c in ev.compute(rows)['coherence'] if "pendant ses 20 s d'exclusion" in c]


def test_shot_by_excluded_player_flagged():
    msgs = _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:50,A,5,tir,arret,,,,,,'])
    assert msgs and '#5' in msgs[0] and 'P1 06:00' in msgs[0]


def test_after_twenty_seconds_not_flagged():
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:35,A,5,tir,arret,,,,,,'])


def test_goal_or_possession_change_in_between_not_flagged():
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:55,B,3,tir,but,,,,,,', '1,5:50,A,5,tir,arret,,,,,,'])
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:56,B,3,tir,hors_cadre,,,,,,', '1,5:48,A,5,passe,reussie,,,,7,,'])
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:55,A,,possession,tir_rate,,,,,,', '1,5:45,A,5,tir,arret,,,,,,'])


def test_other_player_or_other_period_not_flagged():
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:50,A,6,tir,arret,,,,,,'])
    assert not _msgs(['1,0:05,A,5,exclusion,,,,,,,', '2,7:55,A,5,tir,arret,,,,,,'])
