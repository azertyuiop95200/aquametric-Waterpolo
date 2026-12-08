"""P1-270 : après une brutalité, l'équipe joue 4 min de jeu effectif en infériorité (remplaçante après 4 min,
World Aquatics) — un tir « en supériorité » / « en infériorité » 1 à 4 min après n'était plus couvert par la fenêtre
de 20 s et était signalé à tort « sans exclusion codée »."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return checks(events, names=NAMES)


def test_superiority_shot_two_minutes_after_brutality_is_not_flagged():
    msgs = _msgs("1,6:00,A,5,brutality,,\n1,4:00,B,9,tir,but,superiorite\n1,3:50,A,3,tir,arret,inferiorite\n")
    assert not [m for m in msgs if 'sans exclusion' in m], msgs


def test_brutality_man_down_spans_the_next_period():
    # Brutalité à P1 01:00 : 1 min en P1, 3 min encore en P2 (jusqu'à P2 05:00).
    msgs = _msgs("1,1:00,A,5,brutality,,\n2,6:00,B,9,tir,but,superiorite\n")
    assert not [m for m in msgs if 'sans exclusion' in m], msgs


def test_after_four_minutes_and_plain_exclusion_still_flagged():
    msgs = _msgs("1,6:00,A,5,brutality,,\n1,1:30,B,9,tir,but,superiorite\n")
    assert [m for m in msgs if 'Lille' in m and 'en supériorité' in m and 'sans exclusion' in m], msgs
    msgs = _msgs("1,6:00,A,5,exclusion,,\n1,4:00,B,9,tir,but,superiorite\n")
    assert [m for m in msgs if 'Lille' in m and 'en supériorité' in m and 'sans exclusion' in m], msgs


def test_superiority_possession_after_brutality_is_covered():
    msgs = _msgs("1,6:00,A,5,brutality,,\n1,4:30,B,,possession,,superiorite\n1,4:10,B,9,tir,arret,superiorite\n")
    assert not [m for m in msgs if 'sans exclusion' in m], msgs
