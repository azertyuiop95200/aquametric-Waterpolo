"""P2-1445 : tir ou passe d'une équipe 1 s après SA PROPRE faute (ordinaire, exclusion, penalty concédé), sans autre action
codée entre les deux : rien ne le signalait (après sa faute, le ballon est à l'adversaire). Signalé seulement."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "après une faute de la même équipe"


def _msgs(body):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return [m for m in checks(events, names=NAMES) if KEY in m]


def test_shot_or_pass_right_after_own_foul_flagged():
    msgs = _msgs("1,5:00,A,5,faute,,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")
    assert msgs == ["1 tir / passe codé 1 s après une faute de la même équipe, sans autre action codée entre les deux (1er : faute #5 "
                    "de Nice à P1 05:00, puis tir #6 de Nice à P1 04:59) — après sa faute, le ballon est à l'adversaire (coup franc ou "
                    "penalty) : équipe d'une ligne inversée ou chrono à vérifier."], msgs
    assert len(_msgs("1,5:00,A,5,exclusion,,,,\n1,4:59,A,6,passe,reussie,,,8\n")) == 1
    assert len(_msgs("1,5:00,A,5,penalty_concede,,,,\n1,4:59,A,6,tir,but,jeu_place,,\n")) == 1
    # Faute + exclusion de la même action, puis deux tirs : un signalement par tir
    msgs = _msgs("1,5:00,A,5,faute,,,,\n1,5:00,A,5,exclusion,,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n"
                 "3,5:00,A,2,faute,,,,\n3,4:59,A,9,passe,ratee,,,8\n")
    assert len(msgs) == 1 and msgs[0].startswith('2 tirs / passes codés'), msgs


def test_plausible_sequences_not_flagged():
    assert not _msgs("1,5:00,A,5,faute,,,,\n1,5:00,A,6,tir,arret,jeu_place,,\n")  # même instant : ordre inconnu
    assert not _msgs("1,5:00,A,5,faute,,,,\n1,4:58,A,6,tir,arret,jeu_place,,\n")  # 2 s
    assert not _msgs("1,5:00,A,5,faute,,,,\n1,4:59,B,7,perte,,,,\n1,4:59,A,6,tir,arret,jeu_place,,\n")  # perte adverse
    assert not _msgs("1,5:00,A,5,exclusion,,,,\n1,5:00,B,7,exclusion,,,,\n1,4:59,A,6,passe,reussie,,,8\n")  # double exclusion
    assert not _msgs("1,5:00,A,5,faute,,,,\n1,4:59,B,6,tir,arret,jeu_place,,\n")  # tir de l'équipe qui subit la faute
    assert not _msgs("1,0:01,A,5,faute,,,,\n2,8:00,A,6,tir,arret,jeu_place,,\n")  # autre période
