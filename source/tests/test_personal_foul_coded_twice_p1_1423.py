"""P1-1423 : la même exclusion (ou le même penalty concédé) d'une joueuse codée deux fois, au même instant ou pendant ses
20 s d'exclusion, passait sans un mot alors qu'elle compte 2 fautes personnelles (3e faute avancée)."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks, personal_fouls
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _events(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return events


def _twice(body):
    return [m for m in checks(_events(body), names=NAMES) if 'codée deux fois' in m or 'codées deux fois' in m]


def test_same_exclusion_same_instant_or_within_window_is_flagged_once():
    msgs = _twice("1,6:00,A,5,exclusion,,\n1,6:00,A,5,exclusion,,\n")
    assert len(msgs) == 1 and msgs[0].startswith('1 faute personnelle') and 'Nice #5' in msgs[0] and 'au même instant' in msgs[0], msgs
    msgs = _twice("1,6:00,A,5,exclusion,,\n1,5:55,A,5,exclusion,,\n")
    assert len(msgs) == 1 and "5 s d'écart" in msgs[0] and 'pendant son exclusion' in msgs[0], msgs
    msgs = _twice("1,6:00,B,9,penalty_concede,,\n1,5:58,B,9,penalty_concede,,\n")
    assert len(msgs) == 1 and 'penalty concédé' in msgs[0] and 'pendant son exclusion' not in msgs[0], msgs
    # Rien n'est fusionné : les 2 fautes restent comptées (signalées seulement).
    assert personal_fouls(_events("1,6:00,A,5,exclusion,,\n1,6:00,A,5,exclusion,,\n"))[('A', '5')]['fautes'] == 2


def test_legit_cases_not_flagged():
    # Ballon récupéré ou but entre les deux : réentrée, nouvelle faute possible.
    assert not _twice("1,6:00,A,5,exclusion,,\n1,5:55,B,3,tir,arret,\n1,5:45,A,5,exclusion,,\n")
    assert not _twice("1,6:00,A,5,exclusion,,\n1,5:52,B,3,tir,but,\n1,5:40,A,5,exclusion,,\n")
    # Penalty tiré entre deux penalties concédés.
    assert not _twice("1,6:00,B,9,penalty_concede,,\n1,5:58,A,4,tir,arret,penalty\n1,5:50,B,9,penalty_concede,,\n")
    # Après les 20 s, autre joueuse, autre équipe, autre période, exclusion + penalty (brutalité, P1-1050).
    assert not _twice("1,6:00,A,5,exclusion,,\n1,5:35,A,5,exclusion,,\n")
    assert not _twice("1,6:00,A,5,exclusion,,\n1,5:55,A,6,exclusion,,\n1,5:50,B,5,exclusion,,\n")
    assert not _twice("1,0:05,A,5,exclusion,,\n2,7:55,A,5,exclusion,,\n")
    assert not _twice("1,6:00,A,5,exclusion,,\n1,6:00,A,5,penalty_concede,,\n")
