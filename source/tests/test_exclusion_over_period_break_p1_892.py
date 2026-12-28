"""P1-892 : une exclusion se compte en temps de jeu effectif et continue à la période suivante (World Aquatics, art. 2.3.8.1 et
10.5.2.1) : le but à 6 contre 5 marqué juste après la pause est la suite de cette exclusion, pas une occasion de plus."""
from analytics.advanced import coverage
from analytics.events import compute, load_events
from analytics.rules import RULES_2025

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,note\n'
EXCL = '1,0:05,B,4,exclusion,,,'
GOAL = '2,7:50,A,5,tir,but,superiorite,'  # 15 s de jeu après l'exclusion


def _load(rows):
    events, errors = load_events(HEAD + '\n'.join(rows) + '\n')
    assert not errors
    return events


def _stats(*rows):
    return compute(_load(rows), rules=RULES_2025)


def _occ(S):
    a, b = S['equipes']['A'], S['equipes']['B']
    return a['sup_buts'], a['sup_occasions'], b['inf_occasions'], a['sup_occasions_plancher']


def test_goal_after_the_break_is_the_same_power_play():
    S = _stats(EXCL, GOAL)
    assert _occ(S) == (1, 1, 1, False)
    a = S['equipes']['A']
    assert a['sup_pct'] == 100 and a['sup_occasions_fin_periode'] == 0
    assert [a['par_periode'][p]['sup_occasions'] for p in (1, 2)] == [0, 1]
    assert S['apres_exclusion']['A'] == {'exclusions': 1, 'suivies_but': 1, 'suivies_but_encaisse': 0, 'fenetre_incomplete': 0}
    assert S['fautes_graves'][0]['but_adverse_20s'] is True
    assert S['fautes_graves'][0]['periode'] == 1  # la faute reste dans sa période
    assert not [m for m in S['coherence'] if 'supériorité' in m]


def test_coverage_is_measured_not_partial():
    def state(rows):
        return next(str(f) for f in coverage(_load(rows)) if 'Supériorité, infériorité' in str(f))
    assert state([EXCL, GOAL]) == state(['2,8:00,B,4,exclusion,,,', GOAL])


def test_possession_line_counts_once():
    assert _occ(_stats(EXCL, '2,7:52,A,,possession,tir_rate,superiorite,'))[:3] == (0, 1, 1)


def test_not_carried_without_proof():
    # Trop tard (18 s + 2 s de saisie), but marqué entre-temps, période non suivante : comportement inchangé.
    assert _occ(_stats(EXCL, '2,7:40,A,5,tir,but,superiorite,')) == (1, 2, 2, True)
    assert _occ(_stats(EXCL, '1,0:01,B,2,tir,but,inferiorite,', GOAL))[1] == 2
    assert _occ(_stats(EXCL, '2,7:55,B,7,exclusion,,,', GOAL)) == (1, 2, 2, False)
    # Situation codée « jeu_place » : aucune occasion déduite à travers la pause ; « suivie d'un but » reste un fait
    # chronologique en temps de jeu effectif (P1-1564 : comme dans une même période, l'exclusion continuant après la pause).
    S = _stats(EXCL, '2,7:50,A,5,tir,but,jeu_place,')
    assert S['apres_exclusion']['A']['suivies_but'] == 1 and _occ(S)[1] == 1


def test_same_period_unchanged():
    S = _stats('1,5:00,B,4,exclusion,,,', '1,4:50,A,5,tir,but,superiorite,', EXCL)
    assert _occ(S) == (1, 2, 2, False) and S['equipes']['A']['sup_occasions_fin_periode'] == 1
