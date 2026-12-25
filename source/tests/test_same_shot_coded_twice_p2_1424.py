"""P2-1424 : le même tir non marqué (même tireuse, même issue) codé deux fois au même instant passait sans un mot : tirs,
arrêts et tirs cadrés comptés en trop. Les buts avaient déjà leur contrôle (« 2 buts codés au même instant »)."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _dup(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if 'tirs «' in m and 'au même instant' in m]


def test_same_saved_shot_twice_is_flagged():
    msgs = _dup("1,6:00,A,5,tir,arret,\n1,6:00,A,5,tir,arret,\n")
    assert len(msgs) == 1 and 'Nice #5' in msgs[0] and '2 tirs « arrêt »' in msgs[0] and 'P1 06:00' in msgs[0], msgs
    msgs = _dup("1,6:00,A,5,tir,hors_cadre,\n1,6:00,A,5,tir,hors_cadre,\n2,3:00,B,7,tir,arret,\n2,3:00,B,7,tir,arret,\n")
    assert len(msgs) == 1 and 'et 1 autre cas' in msgs[0], msgs


def test_different_shooter_issue_instant_or_goals_not_flagged_here():
    assert not _dup("1,6:00,A,5,tir,arret,\n1,6:00,A,6,tir,arret,\n")
    assert not _dup("1,6:00,A,5,tir,contre,\n1,6:00,A,5,tir,arret,\n")
    assert not _dup("1,6:00,A,5,tir,arret,\n1,5:58,A,5,tir,arret,\n")
    assert not _dup("1,6:00,A,5,tir,arret,\n1,6:00,B,5,tir,arret,\n")
    assert not _dup("1,6:00,A,5,tir,but,\n1,6:00,A,5,tir,but,\n")  # contrôle 4 (buts au même instant)
