"""P1-1428 : un contre codé pour l'équipe dont le tir est contré au même instant (ou une interception pour l'équipe qui
perd le ballon au même instant) n'était pas signalé : contres / interceptions comptés à la mauvaise équipe."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if "équipe inversée ?" in m and ("contre" in m or "interception" in m)]


def test_block_coded_for_shooting_team_flagged():
    msgs = _msgs("1,5:00,A,5,tir,contre,\n1,5:00,A,3,contre,,\n")
    assert len(msgs) == 1 and '1 contre codé' in msgs[0] and 'Nice #3' in msgs[0] and 'P1 05:00' in msgs[0], msgs


def test_steal_coded_for_losing_team_flagged():
    msgs = _msgs("1,5:00,A,5,perte,,\n1,4:59,A,3,interception,,\n1,3:00,B,4,perte,,\n1,3:00,B,2,interception,,\n")
    assert len(msgs) == 1 and '2 interceptions codées' in msgs[0] and 'Nice #3' in msgs[0], msgs


def test_normal_blocks_and_steals_not_flagged():
    assert not _msgs("1,5:00,A,5,tir,contre,\n1,5:00,B,3,contre,,\n")
    assert not _msgs("1,5:00,A,5,perte,,\n1,5:00,B,3,interception,,\n")
    # Contre / interception isolés, ou loin de la ligne de la même équipe : rien ici.
    assert not _msgs("1,5:00,B,3,contre,,\n1,4:00,A,5,tir,arret,\n")
    assert not _msgs("1,5:00,A,5,perte,,\n1,4:50,A,3,interception,,\n")
    assert not _msgs("1,5:00,A,5,tir,arret,\n1,5:00,A,3,contre,,\n")
    # Lignes des deux équipes au même instant : on ne devine pas.
    assert not _msgs("1,5:00,A,5,tir,contre,\n1,5:00,B,6,tir,contre,\n1,5:00,A,3,contre,,\n")
