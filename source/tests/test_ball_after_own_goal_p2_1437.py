"""P2-1437 : possession ou passe de l'équipe qui vient de marquer, moins de 3 s après son but et sans action adverse entre
les deux, n'était pas signalée (l'adversaire remet en jeu au centre). Rien corrigé."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "possession / passe codée"
KEYS = "possessions / passes codées"


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if KEY in m or KEYS in m]


def test_possession_or_pass_after_own_goal_flagged():
    msgs = _msgs("1,5:00,A,5,tir,but,jeu_place,,\n1,4:59,A,,possession,perte,jeu_place,,\n")
    assert len(msgs) == 1 and msgs[0].startswith("1 possession / passe codée pour l'équipe qui vient de marquer moins de 3 s de jeu après son but, "
                                                 "sans action adverse entre les deux (1re : Nice, but #5 à P1 05:00 puis possession à P1 04:59)"), msgs
    assert "remet en jeu au centre" in msgs[0] and "à vérifier" in msgs[0]
    msgs = _msgs("1,5:00,A,5,tir,but,jeu_place,,\n1,4:58,A,6,passe,reussie,jeu_place,,7\n")
    assert len(msgs) == 1 and "puis passe #6 à P1 04:58" in msgs[0], msgs


def test_plausible_lines_after_goal_not_flagged():
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place,,\n1,4:59,B,,possession,perte,jeu_place,,\n")  # adversaire : normal
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place,,\n1,4:59,A,,possession,but,jeu_place,,\n")  # possession du but (fin saisie)
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place,,\n1,4:59,A,6,passe,reussie,jeu_place,,5\n")  # passe vers la buteuse
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place,,\n1,4:59,B,8,perte,,jeu_place,,\n1,4:58,A,6,passe,reussie,jeu_place,,7\n")
    assert not _msgs("1,5:00,A,5,tir,but,jeu_place,,\n1,4:57,A,6,passe,reussie,jeu_place,,7\n")  # 3 s
