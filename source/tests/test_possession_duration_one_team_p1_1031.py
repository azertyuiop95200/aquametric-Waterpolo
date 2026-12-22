"""P1-1031 : durée moyenne de possession quand l'adversaire n'a pas ses possessions codées.

Un club code souvent ses SEULES possessions : la durée allait jusqu'à sa possession suivante et comptait l'attaque adverse
(20 s d'attaque + 15 s de ballon adverse = « 35 s »).
"""
from analytics.events import load_events, compute


def _c(t):
    m = 480 - t
    return f"{m // 60}:{m % 60:02d}"


def _avg(rows):
    ev, err = load_events('periode,chrono,equipe,joueur,type,issue\n' + '\n'.join(rows) + '\n')
    assert not err, err
    E = compute(ev)['equipes']
    return E['A']['duree_possession_moy'], E['B']['duree_possession_moy']


def _match(extra):
    rows = []
    for i in range(10):
        t = 35 * i
        rows += [f"1,{_c(t)},A,,possession,tir_rate", f"1,{_c(t + 20)},A,5,tir,arret"] + [r.format(c=_c(t + 30)) for r in extra]
    return rows


def test_only_own_possessions_coded():
    assert _avg(_match([])) == (20.0, None)  # avant : 35.0


def test_opponent_shots_coded_without_their_possessions():
    assert _avg(_match(['1,{c},B,4,tir,arret']))[0] == 20.0


def test_both_teams_coded_unchanged():
    rows = []
    for i in range(10):
        t = 35 * i
        rows += [f"1,{_c(t)},A,,possession,tir_rate", f"1,{_c(t + 20)},A,5,tir,arret",
                 f"1,{_c(t + 20)},B,,possession,tir_rate", f"1,{_c(t + 30)},B,4,tir,arret"]
    assert _avg(rows)[0] == 20.0


def test_reset_by_opponent_exclusion_still_measured():
    # possession sans tir, remise par une exclusion adverse : nouvelle possession de la même équipe 25 s après
    rows = [f"1,{_c(0)},A,,possession,", f"1,{_c(25)},B,3,exclusion,", f"1,{_c(25)},A,,possession,tir_rate",
            f"1,{_c(40)},A,5,tir,arret"]
    assert _avg(rows)[0] == 20.0  # (25 + 15) / 2


def test_possession_without_any_end_not_measured():
    rows = [f"1,{_c(0)},A,,possession,", f"1,{_c(20)},B,4,tir,arret", f"1,{_c(30)},A,,possession,tir_rate",
            f"1,{_c(40)},A,5,tir,arret"]
    assert _avg(rows)[0] == 10.0  # la 1re (fin inconnue) n'est pas mesurée ; avant : (30 + 10) / 2 = 20
