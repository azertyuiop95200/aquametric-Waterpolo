"""P2-529 : tir codé dans les 3 premières secondes d'une période (chrono = durée de la période) — impossible, chaque
période commence par le sprint au centre. Signalé (chrono mal saisi), jamais corrigé."""
from analytics import events as ev
from analytics.consistency import checks
from analytics.pool import Pool

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _rows(body, **kw):
    rows, errors = ev.load_events(HEAD + body, **kw)
    assert not errors, errors
    return rows


def test_goal_at_period_start_is_flagged():
    rows = _rows('1,8:00,A,4,tir,but,,,,,,\n1,0:00,B,5,tir,but,,,,,,\n2,6:00,A,3,tir,arret,,,,,,\n')
    msgs = checks(rows, Pool(), names={'A': 'Metz', 'B': 'Nice'})
    early = [m for m in msgs if 'premières secondes' in m]
    assert len(early) == 1, msgs
    assert '1 tir codé' in early[0] and 'P1 08:00' in early[0] and 'Metz' in early[0]


def test_overtime_and_youth_period_lengths_follow_the_setting():
    # Prolongation de 3 min réglée : tir à 3:00 restant = début de la prolongation -> signalé ; à 2:50 -> non.
    rows = _rows('5,3:00,A,4,tir,but,,,,,,\n5,2:50,B,5,tir,but,,,,,,\n', overtime_s=180)
    early = [m for m in checks(rows, Pool()) if 'premières secondes' in m]
    assert len(early) == 1 and 'Prol. 1 03:00' in early[0], early
    # Périodes de 7 min : 7:00 restant signalé, 7:30 refusé à l'import (hors période) n'est pas en jeu ici.
    rows = _rows('1,7:00,A,4,tir,arret,,,,,,\n1,6:55,B,5,tir,but,,,,,,\n', period_s=420)
    early = [m for m in checks(rows, Pool()) if 'premières secondes' in m]
    assert len(early) == 1 and 'P1 07:00' in early[0], early


def test_shots_after_the_sprint_are_not_flagged():
    rows = _rows('1,7:56,A,4,tir,but,,,,,,\n2,7:30,B,5,tir,but,,,,,,\n1,7:59,A,6,sprint,gagne,,,,,,\n')
    assert not [m for m in checks(rows, Pool()) if 'premières secondes' in m]
