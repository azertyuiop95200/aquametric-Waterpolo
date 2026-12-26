"""P2-1447 : tir / passe (ou temps mort) d'une équipe juste après SON PROPRE tir hors cadre, sans autre action codée entre
les deux : après un tir hors cadre, le ballon revient à l'adversaire (renvoi). Rien ne le signalait. Signalé seulement."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "après un tir hors cadre de la même équipe"
TO_KEY = "vient de tirer hors cadre"


def _all(body):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return checks(events, names=NAMES)


def _msgs(body, key=KEY):
    return [m for m in _all(body) if key in m]


def test_action_right_after_own_miss_flagged():
    msgs = _msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:59,A,6,tir,arret,jeu_place,1,\n")
    assert msgs == ["1 tir / passe codé 1 s après un tir hors cadre de la même équipe, sans autre action codée entre les deux (1er : "
                    "tir hors cadre #5 de Nice à P1 05:00, puis tir #6 de Nice à P1 04:59) — après un tir hors cadre, le ballon "
                    "revient à l'adversaire (renvoi) : équipe d'une ligne inversée, issue du tir ou chrono à vérifier."], msgs
    assert len(_msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:59,A,6,passe,reussie,,,8\n")) == 1
    # La ligne de fin de possession de la même équipe au même instant n'excuse pas.
    assert len(_msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,5:00,A,5,possession,tir_rate,,,\n"
                     "1,4:59,A,6,tir,but,jeu_place,1,\n")) == 1
    msgs = _msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:59,A,6,tir,arret,jeu_place,1,\n"
                 "3,5:00,B,9,tir,hors_cadre,jeu_place,,\n3,4:59,B,2,passe,ratee,,,8\n")
    assert len(msgs) == 1 and msgs[0].startswith('2 tirs / passes codés'), msgs
    # Temps mort de l'équipe qui vient de tirer hors cadre (contrôle 10 sexies).
    msgs = _msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:58,A,2,temps_mort,,,,\n", TO_KEY)
    assert msgs and msgs[0].startswith("1 temps mort codé pour l'équipe qui vient de tirer hors cadre (renvoi pour l'adversaire)"), msgs


def test_plausible_sequences_not_flagged():
    for body in (
        "1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,5:00,A,6,tir,arret,jeu_place,1,\n",  # même instant : ordre inconnu
        "1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:58,A,6,tir,arret,jeu_place,1,\n",  # 2 s
        "1,5:00,A,5,tir,poteau,jeu_place,,\n1,4:59,A,6,tir,but,jeu_place,1,\n",  # poteau : rebond possible
        "1,5:00,A,5,tir,arret,jeu_place,1,\n1,4:59,A,6,passe,reussie,,,8\n",  # arrêt : rebond / corner possible
        "1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:59,B,6,passe,reussie,,,8\n",  # passe de l'adversaire (renvoi)
        "1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,5:00,B,1,relance,ratee,,,\n1,4:59,A,6,tir,arret,jeu_place,1,\n",  # ligne adverse
        "1,0:01,A,5,tir,hors_cadre,jeu_place,,\n2,8:00,A,6,passe,reussie,,,8\n",  # autre période
    ):
        assert not _msgs(body), body
    assert not _msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:58,B,2,temps_mort,,,,\n", TO_KEY)
    assert not _msgs("1,5:00,A,5,tir,hors_cadre,jeu_place,,\n1,4:56,A,2,temps_mort,,,,\n", TO_KEY)  # 4 s
