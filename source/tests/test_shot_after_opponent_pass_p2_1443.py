"""P2-1443 : tir d'une équipe 1 s après une passe RÉUSSIE de l'adversaire, sans autre action codée entre les deux : rien
ne le signalait (la receveuse adverse a le ballon). Signalé seulement."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "après une passe réussie de l'adversaire"


def _msgs(body):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return [m for m in checks(events, names=NAMES) if KEY in m]


def test_shot_right_after_opponent_successful_pass_flagged():
    msgs = _msgs("1,5:00,A,5,passe,reussie,,,7\n1,4:59,B,6,tir,arret,jeu_place,,\n")
    assert msgs == ["1 tir codé 1 s après une passe réussie de l'adversaire, sans autre action codée entre les deux (1er : passe réussie "
                    "#5 de Nice vers #7 à P1 05:00, puis tir de Lille #6 « Arrêt » à P1 04:59) — la receveuse adverse avait le ballon : "
                    "équipe d'une ligne inversée ou chrono à vérifier."], msgs
    # Deux passes réussies de Nice à la suite : toujours un seul tir signalé.
    assert len(_msgs("1,5:01,A,4,passe,reussie,,,5\n1,5:00,A,5,passe,reussie,,,7\n1,4:59,B,6,tir,but,jeu_place,,\n")) == 1


def test_plausible_sequences_not_flagged():
    assert not _msgs("1,5:00,A,5,passe,ratee,,,7\n1,4:59,B,6,tir,arret,jeu_place,,\n")  # passe ratée
    assert not _msgs("1,5:00,A,5,passe,reussie,,,7\n1,5:00,B,6,tir,arret,jeu_place,,\n")  # même instant : ordre inconnu
    assert not _msgs("1,5:00,A,5,passe,reussie,,,7\n1,4:58,B,6,tir,arret,jeu_place,,\n")  # 2 s
    assert not _msgs("1,5:00,A,5,passe,reussie,,,7\n1,5:00,A,7,perte,,,,\n1,4:59,B,6,tir,arret,jeu_place,,\n")  # perte de la receveuse
    assert not _msgs("1,5:00,A,5,passe,reussie,,,7\n1,4:59,B,9,interception,,,,\n1,4:59,B,6,tir,arret,jeu_place,,\n")  # interception
    assert not _msgs("1,5:00,A,5,passe,reussie,,,7\n1,4:59,A,7,tir,arret,jeu_place,,\n")  # tir de l'équipe qui passe
    assert not _msgs("1,0:01,A,5,passe,reussie,,,7\n2,8:00,B,6,tir,arret,jeu_place,,\n")  # autre période
