"""P2-1439 : tir d'une équipe 1 s après sa propre perte de balle, ou après une interception adverse, sans action adverse
entre les deux : rien ne le signalait (le ballon vient de passer à l'adversaire). Signalé seulement."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "après que l'équipe qui tire a perdu le ballon"


def _msgs(body):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return [m for m in checks(events, names=NAMES) if KEY in m]


def test_shot_right_after_own_loss_or_opponent_steal_flagged():
    msgs = _msgs("1,5:00,A,5,perte,,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")
    assert msgs == ["1 tir codé 1 s après que l'équipe qui tire a perdu le ballon, sans action adverse entre les deux (1er : perte #5 de Nice "
                    "à P1 05:00, puis tir de Nice #6 « Arrêt » à P1 04:59) — le ballon venait de passer à l'adversaire : équipe d'une ligne "
                    "inversée ou chrono à vérifier."], msgs
    msgs = _msgs("1,5:00,B,9,interception,,,,\n1,4:59,A,6,tir,but,jeu_place,,\n")
    assert len(msgs) == 1 and "(1er : interception #9 de Lille à P1 05:00, puis tir de Nice #6" in msgs[0], msgs
    # Perte de Nice + interception de Lille au même instant (même action) : toujours signalé, une seule fois.
    msgs = _msgs("1,5:00,A,5,perte,,,,\n1,5:00,B,9,interception,,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")
    assert len(msgs) == 1 and msgs[0].startswith("1 tir codé"), msgs


def test_plausible_sequences_not_flagged():
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,5:00,A,6,tir,arret,jeu_place,,\n")  # même instant : ordre inconnu
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:58,A,6,tir,arret,jeu_place,,\n")  # 2 s : ballon repris possible
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:59,B,9,tir,arret,jeu_place,,\n")  # tir adverse : normal
    assert not _msgs("1,5:00,A,9,interception,,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")  # interception de la tireuse : normal
    assert not _msgs("1,0:01,A,5,perte,,,,\n2,8:00,A,6,tir,arret,jeu_place,,\n")  # autre période
