"""P2-1441 : tir d'une équipe 1 s après une relance RÉUSSIE de la gardienne adverse, sans action adverse entre les deux :
rien ne le signalait (le ballon est à l'adversaire). Même contrôle que P2-1439. Signalé seulement."""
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


def test_shot_right_after_opponent_successful_relance_flagged():
    msgs = _msgs("1,5:00,B,1,relance,reussie,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")
    assert msgs == ["1 tir codé 1 s après que l'équipe qui tire a perdu le ballon, sans action adverse entre les deux (1er : relance "
                    "réussie de la gardienne #1 de Lille à P1 05:00, puis tir de Nice #6 « Arrêt » à P1 04:59) — le ballon venait de "
                    "passer à l'adversaire : équipe d'une ligne inversée ou chrono à vérifier."], msgs


def test_plausible_relance_sequences_not_flagged():
    assert not _msgs("1,5:00,B,1,relance,ratee,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")  # relance ratée : ballon disputé
    assert not _msgs("1,5:00,B,1,relance,reussie,,,\n1,5:00,A,6,tir,arret,jeu_place,,\n")  # même instant : ordre inconnu
    assert not _msgs("1,5:00,B,1,relance,reussie,,,\n1,4:58,A,6,tir,arret,jeu_place,,\n")  # 2 s : ballon repris possible
    assert not _msgs("1,5:00,B,1,relance,reussie,,,\n1,4:59,B,6,tir,arret,jeu_place,,\n")  # tir de l'équipe de la relance
    assert not _msgs("1,5:00,B,1,relance,reussie,,,\n1,4:59,B,7,perte,,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")  # perte adverse
    assert not _msgs("1,5:00,A,1,relance,reussie,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")  # relance de la tireuse
