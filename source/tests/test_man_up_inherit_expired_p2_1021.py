"""P2-1021 : tir sans situation après la fin de l'exclusion, dans une possession codée 6c5 : il n'hérite plus du surnombre."""
from analytics.events import compute, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _ev(body):
    ev, err = load_events(HEAD + body)
    assert not err
    return ev


def _goal(ev):
    return next(e for e in ev if e['type'] == 'tir' and e['issue'] == 'but')


def test_shot_after_expired_man_up_is_even_strength():
    ev = _ev('1,6:00,B,5,exclusion,,\n'
             '1,6:00,A,,possession,,superiorite\n'
             '1,5:34,A,9,tir,but,\n')  # 26 s plus tard : l'exclue est revenue
    g = _goal(ev)
    assert g['situation'] == 'jeu_place' and not g.get('situation_heritee')
    E = compute(ev)['equipes']['A']
    assert E['sup_buts'] == 0 and E['sup_occasions'] == 1


def test_shot_within_exclusion_still_inherits():
    ev = _ev('1,6:00,B,5,exclusion,,\n'
             '1,6:00,A,,possession,,superiorite\n'
             '1,5:42,A,9,tir,but,\n')
    assert _goal(ev)['situation'] == 'superiorite'
    assert compute(ev)['equipes']['A']['sup_buts'] == 1


def test_second_exclusion_during_possession_extends_window():
    ev = _ev('1,6:00,B,5,exclusion,,\n'
             '1,6:00,A,,possession,,superiorite\n'
             '1,5:50,B,6,exclusion,,\n'
             '1,5:34,A,9,tir,but,\n')  # 16 s après la 2e exclusion
    assert _goal(ev)['situation'] == 'superiorite'


def test_possession_started_before_exclusion_unchanged():
    # aucune exclusion codée au début de la possession : la possession a pu commencer avant elle, héritage inchangé
    ev = _ev('1,6:00,A,,possession,,superiorite\n'
             '1,5:58,B,5,exclusion,,\n'
             '1,5:30,A,9,tir,but,\n')
    assert _goal(ev)['situation'] == 'superiorite'


def test_man_down_possession_after_return_is_even():
    ev = _ev('1,6:00,A,5,exclusion,,\n'
             '1,6:00,A,,possession,,inferiorite\n'
             '1,5:30,A,9,tir,but,\n')
    assert _goal(ev)['situation'] == 'jeu_place'
