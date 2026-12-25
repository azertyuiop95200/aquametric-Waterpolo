"""P1-1422 : une joueuse exclue qui « marque » elle-même pendant ses 20 s d'exclusion n'était pas signalée : le contrôle
1b s'arrêtait sur le but (qui met fin à une exclusion) avant de regarder qui l'avait marqué."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _msgs(lines):
    rows, errors = ev.load_events(HEAD + '\n'.join(lines) + '\n')
    assert not errors, errors
    return [c for c in ev.compute(rows)['coherence'] if "pendant ses 20 s d'exclusion" in c]


def test_goal_scored_by_the_excluded_player_is_flagged():
    msgs = _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:50,A,5,tir,but,,,,,,'])
    assert len(msgs) == 1 and '#5' in msgs[0] and 'P1 06:00' in msgs[0] and 'P1 05:50' in msgs[0], msgs


def test_goal_by_a_teammate_or_after_possession_change_still_not_flagged():
    # But d'une coéquipière : il met fin à l'exclusion ; la joueuse revenue peut ensuite jouer.
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:50,A,6,tir,but,,,,,,', '1,5:45,A,5,tir,arret,,,,,,'])
    # Ballon récupéré par son équipe : réentrée immédiate, son but est possible.
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:55,B,3,tir,arret,,,,,,', '1,5:48,A,5,tir,but,,,,,,'])
    # Après les 20 s : rien.
    assert not _msgs(['1,6:00,A,5,exclusion,,,,,,,', '1,5:35,A,5,tir,but,,,,,,'])


def test_own_goal_in_the_last_seconds_of_the_exclusion_is_accepted():
    # Chrono saisi à la seconde : réentrée à 20 s puis but à la même seconde, ou à 18–19 s, toléré.
    assert not _msgs(['1,7:00,A,5,exclusion,,,,,,,', '1,6:40,A,5,tir,but,,,,,,'])
    assert not _msgs(['1,7:00,A,5,exclusion,,,,,,,', '1,6:42,A,5,tir,but,,,,,,'])
    assert _msgs(['1,7:00,A,5,exclusion,,,,,,,', '1,6:44,A,5,tir,but,,,,,,'])
