"""P1-266 : tir de séance de tirs au but codé avant la fin du match -> signalé (jamais déplacé)."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
MATCH = ['1,6:00,A,2,tir,but,jeu_place,,,,,', '4,3:00,B,3,tir,but,jeu_place,,,,,',
         '4,1:00,A,4,tir,arret,jeu_place,,,,,']


def _coherence(lines):
    rows, errors = ev.load_events(HEAD + '\n'.join(lines) + '\n')
    assert not errors, errors
    return [c for c in ev.compute(rows)['coherence'] if 'avant le dernier événement du match' in c]


def test_shootout_coded_mid_period_four_flagged():
    so = ['4,5:00,A,5,tir,but,tirs_au_but,,,,,', '4,5:00,B,6,tir,arret,tirs_au_but,,,,,']
    msgs = _coherence(MATCH + so)
    assert msgs and '2 tirs de séance codés' in msgs[0] and 'période 4' in msgs[0]


def test_shootout_after_match_not_flagged():
    for so in (['4,0:00,A,5,tir,but,tirs_au_but,,,,,', '4,0:00,B,6,tir,arret,tirs_au_but,,,,,'],
               ['TAB,0:00,A,5,tir,but,tirs_au_but,,,,,', 'TAB,0:00,B,6,tir,arret,tirs_au_but,,,,,']):
        assert not _coherence(MATCH + so)


def test_shootout_rows_kept_out_of_score():
    so = ['4,5:00,A,5,tir,but,tirs_au_but,,,,,', '4,5:00,B,6,tir,arret,tirs_au_but,,,,,']
    rows, _ = ev.load_events(HEAD + '\n'.join(MATCH + so) + '\n')
    S = ev.compute(rows)
    assert (S['equipes']['A']['buts'], S['equipes']['B']['buts']) == (1, 1)
