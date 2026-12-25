"""P2-1426 : un tir de penalty codé pour l'équipe qui venait elle-même de concéder le penalty (équipe inversée) n'était
signalé que par « fautes probablement non codées » (contrôle 4c), sans dire que l'équipe du tir ou de la faute était
sans doute inversée."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if "qui vient de concéder le penalty" in m]


def test_penalty_shot_by_the_conceding_team_is_flagged():
    msgs = _msgs("1,6:00,A,5,penalty_concede,,\n1,5:59,A,7,tir,but,penalty\n")
    assert len(msgs) == 1 and 'Nice' in msgs[0] and 'P1 06:00' in msgs[0] and 'P1 05:59' in msgs[0] and 'Lille' in msgs[0], msgs


def test_normal_penalties_not_flagged():
    assert not _msgs("1,6:00,B,5,penalty_concede,,\n1,5:59,A,7,tir,but,penalty\n")
    # Fautes des deux équipes juste avant : on ne devine pas.
    assert not _msgs("1,6:10,A,5,penalty_concede,,\n1,6:00,B,5,penalty_concede,,\n1,5:59,A,7,tir,but,penalty\n")
    # Faute de l'équipe loin avant (> 30 s) ou dans une autre période ; aucune faute codée.
    assert not _msgs("1,7:00,A,5,penalty_concede,,\n1,5:59,A,7,tir,but,penalty\n")
    assert not _msgs("1,0:05,A,5,penalty_concede,,\n2,7:50,A,7,tir,but,penalty\n")
    assert not _msgs("1,5:59,A,7,tir,but,penalty\n")
