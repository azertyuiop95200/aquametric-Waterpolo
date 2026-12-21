"""P1-275 : après une brutalité, l'équipe joue à 6 (gardienne comprise) pendant 4 min de jeu effectif (World Aquatics) ;
une remplaçante entrée avant la fin des 4 min (7 joueuses en jeu d'après les entrées/sorties) n'était pas signalée,
puisque l'effectif restait ≤ 7."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
LINEUP = ''.join(f"1,8:00,A,{n},entree,,\n" for n in range(1, 8))


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return checks(events, names=NAMES)


def _early(msgs):
    return [m for m in msgs if 'après la brutalité' in m]


def test_substitute_entering_two_minutes_after_brutality_is_flagged():
    msgs = _msgs(LINEUP + "1,6:00,A,5,brutality,,\n1,4:00,A,9,entree,,\n")
    flagged = _early(msgs)
    assert len(flagged) == 1, msgs
    assert 'Nice' in flagged[0] and '#9' in flagged[0] and '#5' in flagged[0] and '2:00' in flagged[0], flagged
    assert not [m for m in msgs if 'joueuses en jeu' in m and 'maximum' in m], msgs


def test_window_spans_the_next_period():
    # Brutalité à P1 01:00 : 1 min en P1 + 3 min en P2 ; entrée à P2 06:00 = 3 min de jeu après.
    msgs = _msgs(LINEUP + "1,1:00,A,5,brutality,,\n2,6:00,A,9,entree,,\n")
    assert len(_early(msgs)) == 1 and '3:00' in _early(msgs)[0], msgs


def test_after_four_minutes_swap_or_plain_exclusion_not_flagged():
    # Entrée après 4 min de jeu effectif : règle respectée.
    assert not _early(_msgs(LINEUP + "1,6:00,A,5,brutality,,\n1,1:55,A,9,entree,,\n"))
    # Changement (sortie + entrée au même instant) pendant les 4 min : toujours 6 en jeu.
    assert not _early(_msgs(LINEUP + "1,6:00,A,5,brutality,,\n1,4:00,A,2,sortie,,\n1,4:00,A,9,entree,,\n"))
    # Exclusion ordinaire : la joueuse revient, aucune règle des 4 min.
    assert not _early(_msgs(LINEUP + "1,6:00,A,5,exclusion,,\n1,4:00,A,9,entree,,\n"))
    # Fautive jamais entrée d'après les entrées/sorties : effectif non représentatif, rien de deviné.
    assert not _early(_msgs(LINEUP + "1,6:00,A,11,brutality,,\n1,4:00,A,9,entree,,\n"))
