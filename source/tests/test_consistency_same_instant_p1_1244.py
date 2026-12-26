"""P1-1244 : codage fait sans chrono (lecteur YouTube indisponible, chrono du tableau jamais réglé) : toutes les actions à
8:00, buts des deux équipes au même instant. Le rapport présentait évolution du score et « temps en tête » comme mesurés,
sans aucun avertissement (« Aucune incohérence détectée »). Désormais signalé (jamais corrigé)."""
from analytics import events as ev
from analytics.consistency import checks
from analytics.pool import Pool

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
NAMES = {'A': 'Granville', 'B': 'Rivales'}


def _rows(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return rows


def test_all_actions_at_same_instant_flagged():
    rows = _rows('1,8:00,A,5,tir,but,,6.5,8.9,,,\n1,8:00,A,7,tir,arret,,4.7,6,,,\n1,8:00,B,3,tir,but,,3,11.9,,,\n'
                 '1,8:00,A,5,exclusion,,,,,,,\n')
    msgs = checks(rows, Pool(), NAMES)
    assert any('Granville et Rivales marquent au même instant (P1 08:00)' in m and 'impossible' in m for m in msgs), msgs
    assert any('4 actions sur 4 codées au même instant (P1 08:00)' in m and 'chrono non saisi' in m for m in msgs), msgs
    # visible dans le rapport (contrôles de cohérence)
    assert ev.compute(rows)['coherence'] == checks(rows, Pool(), ev.compute(rows)['noms'])


def test_normal_coding_not_flagged():
    rows = _rows('1,7:00,A,5,exclusion,,,,,,,\n1,6:40,A,5,tir,but,,3,10,,,\n1,6:00,B,7,possession,but,,,,,,\n1,5:50,B,7,tir,but,,,,,,\n')
    assert checks(rows, Pool()) == []
    # exclusions compensées (une par équipe, même instant) : 2 actions sur 5 seulement, rien de signalé
    rows = _rows('1,7:00,A,5,exclusion,,,,,,,\n1,7:00,B,4,exclusion,,,,,,,\n1,6:40,A,5,tir,but,,3,10,,,\n'
                 '1,6:00,B,7,tir,arret,,,,,,\n1,5:50,B,7,tir,but,,,,,,\n')
    assert not [m for m in checks(rows, Pool()) if 'même instant' in m]
