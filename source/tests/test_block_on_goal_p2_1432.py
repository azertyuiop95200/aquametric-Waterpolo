"""P2-1432 : un contre codé au même instant qu'un but adverse, sans autre tir adverse à cet instant, n'était pas signalé :
un tir contré ne finit pas au fond (issue du tir fausse, ou contre en trop)."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place\n{p},7:00,B,4,tir,hors_cadre,jeu_place\n" for p in (1, 2, 3, 4))


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + BASE + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if "au même instant qu'un but adverse" in m]


def test_block_on_goal_flagged():
    msgs = _msgs("1,5:00,A,5,tir,but,jeu_place\n1,5:00,B,2,contre,,\n2,3:00,B,6,tir,but,jeu_place\n2,2:59,A,4,contre,,\n")
    assert len(msgs) == 1 and msgs[0].startswith("2 contres codés") and 'Lille #2 à P1 05:00' in msgs[0] \
        and 'but de Nice #5 à P1 05:00' in msgs[0] and 'à vérifier' in msgs[0], msgs


def test_consistent_or_deflection_blocks_not_flagged():
    assert not _msgs("1,5:00,A,5,tir,contre,jeu_place\n1,5:00,B,2,contre,,\n")
    # Déviation possible : tir hors cadre / arrêté avec un contre au même instant.
    assert not _msgs("1,5:00,A,5,tir,hors_cadre,jeu_place\n1,5:00,B,2,contre,,\n1,4:00,A,5,tir,arret,jeu_place\n1,4:00,B,2,contre,,\n")
    # Deux tirs au même instant (un contré, un but sur le rebond) : rien.
    assert not _msgs("1,5:00,A,5,tir,contre,jeu_place\n1,5:00,A,6,tir,but,jeu_place\n1,5:00,B,2,contre,,\n")
    # Plus d'une seconde d'écart, autre période : rien.
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place\n1,4:57,B,2,contre,,\n")
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place\n2,5:00,B,2,contre,,\n")
