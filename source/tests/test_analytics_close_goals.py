"""P1-57 : deux buts de la même équipe à ≤ 3 s de jeu d'écart = doublon probable (signalé, jamais retiré)."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _compute(lines):
    rows, errors = ev.load_events(HEAD + '\n'.join(lines) + '\n')
    assert not errors, errors
    return ev.compute(rows)


def test_two_goals_two_seconds_apart_flagged_but_counted():
    S = _compute(['1,5:00,A,3,tir,but,,,,,,', '1,4:58,A,4,tir,but,,,,,,'])
    assert S['equipes']['A']['buts'] == 2
    assert any('deux buts à 2 s' in c and 'P1 05:00' in c for c in S['coherence'])


def test_other_team_or_far_apart_not_flagged():
    assert not any('deux buts à' in c for c in _compute(['1,5:00,A,3,tir,but,,,,,,', '1,4:58,B,4,tir,but,,,,,,'])['coherence'])
    assert not any('deux buts à' in c for c in _compute(['1,5:00,A,3,tir,but,,,,,,', '1,4:40,A,4,tir,but,,,,,,'])['coherence'])
