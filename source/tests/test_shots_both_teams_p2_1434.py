"""P2-1434 : tirs des deux équipes au même instant (≤ 1 s, même période) n'étaient pas signalés ; P2-1435 : tir non marqué
de l'équipe qui vient de marquer moins de 3 s après son but, sans action adverse entre les deux, non plus. Rien corrigé."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1\n{p},7:00,B,4,tir,hors_cadre,jeu_place,\n" for p in (1, 2, 3, 4))


def _msgs(body, key):
    _, rows, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if key in m]


BOTH = "pour les deux équipes au même instant"
AFTER = "pour l'équipe qui vient de marquer"


def test_shots_of_both_teams_same_instant_flagged():
    msgs = _msgs("1,5:00,A,5,tir,but,jeu_place,\n1,5:00,B,6,tir,arret,jeu_place,1\n", BOTH)
    assert len(msgs) == 1 and msgs[0].startswith("1 paire de tirs codée pour les deux équipes au même instant (1re : Nice #5 « But » à P1 05:00, "
                                                 "Lille #6 « Arrêt » à P1 05:00)"), msgs
    assert "à vérifier" in msgs[0]
    msgs = _msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,\n1,4:59,B,6,tir,arret,jeu_place,1\n2,3:00,B,8,tir,but,jeu_place,\n2,3:01,A,2,tir,contre,jeu_place,\n", BOTH)
    assert len(msgs) == 1 and msgs[0].startswith("2 paires de tirs codées"), msgs


def test_shots_of_both_teams_apart_or_other_period_not_flagged():
    assert not _msgs("1,5:00,A,5,tir,arret,jeu_place,1\n1,4:58,B,6,tir,but,jeu_place,\n", BOTH)  # 2 s : contre-attaque éclair
    assert not _msgs("1,5:00,A,5,tir,arret,jeu_place,1\n2,5:00,B,6,tir,but,jeu_place,\n", BOTH)  # autre période


def test_shot_right_after_own_goal_flagged():
    msgs = _msgs("1,5:00,A,5,tir,but,jeu_place,\n1,4:58,A,6,tir,hors_cadre,jeu_place,\n", AFTER)
    assert len(msgs) == 1 and msgs[0].startswith("1 tir codé pour l'équipe qui vient de marquer moins de 3 s de jeu après son but, sans action adverse "
                                                 "entre les deux (1er : Nice, but #5 à P1 05:00 puis tir #6 « Hors cadre » à P1 04:58)"), msgs
    assert "remet en jeu au centre" in msgs[0]


def test_shot_after_goal_with_opponent_action_or_later_not_flagged():
    # Interception adverse… puis perte : action adverse codée entre les deux -> rien.
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place,\n1,4:59,B,6,perte,,jeu_place,\n1,4:58,A,6,tir,hors_cadre,jeu_place,\n", AFTER)
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place,\n1,4:57,A,6,tir,hors_cadre,jeu_place,\n", AFTER)  # 3 s : pas sûr
    # Tir arrêté PUIS but sur le rebond (ordre normal) : rien.
    assert not _msgs("1,5:01,A,6,tir,arret,jeu_place,1\n1,5:00,A,5,tir,but,jeu_place,\n", AFTER)
