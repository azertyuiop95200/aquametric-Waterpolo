"""P2-1427 : la même tireuse codée deux fois au même instant avec des issues différentes (« hors cadre » puis « but ») :
un seul tir codé deux fois, aucun contrôle ne le disait (4 bis ne regardait que la même issue)."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if "issues différentes" in m]


def test_same_shooter_same_instant_two_outcomes_flagged():
    msgs = _msgs("1,5:00,A,5,tir,hors_cadre,\n1,5:00,A,5,tir,but,\n1,4:00,B,3,tir,arret,\n1,4:00,B,3,tir,poteau,\n")
    assert len(msgs) == 1, msgs
    assert 'Nice' in msgs[0] and '#5' in msgs[0] and 'but / hors cadre' in msgs[0] and 'P1 05:00' in msgs[0]
    assert 'et 1 autre cas' in msgs[0]


def test_other_cases_not_flagged():
    # Autre tireuse, autre instant, autre équipe, même issue (contrôle 4 bis), tireuse inconnue : rien ici.
    assert not _msgs("1,5:00,A,5,tir,hors_cadre,\n1,5:00,A,6,tir,but,\n")
    assert not _msgs("1,5:00,A,5,tir,hors_cadre,\n1,4:58,A,5,tir,but,\n")
    assert not _msgs("1,5:00,A,5,tir,hors_cadre,\n1,5:00,B,5,tir,but,\n")
    assert not _msgs("1,5:00,A,5,tir,arret,\n1,5:00,A,5,tir,arret,\n")
    assert not _msgs("1,5:00,A,5,tir,hors_cadre,\n2,5:00,A,5,tir,but,\n")
