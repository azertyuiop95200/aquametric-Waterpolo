"""P2-1442 : temps mort demandé par une équipe 1 à 3 s après qu'elle a perdu le ballon (perte, interception ou relance
réussie adverse), sans autre action codée entre les deux : rien ne le signalait quand les possessions ne sont pas codées
(contrôle 4j-bis). Seule l'équipe en possession (ou l'une ou l'autre après un but) peut demander un temps mort."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "temps mort codé pour l'équipe qui vient de perdre le ballon"
KEY_4J = "pour l'équipe qui n'a pas le ballon d'après la dernière possession"


def _all(body):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return checks(events, names=NAMES)


def _msgs(body):
    return [m for m in _all(body) if KEY in m]


def test_timeout_right_after_own_loss_flagged():
    msgs = _msgs("1,5:00,A,5,perte,,,,\n1,4:59,A,,temps_mort,,,,\n")
    assert msgs == ["1 temps mort codé pour l'équipe qui vient de perdre le ballon, sans autre action codée entre les deux (1er : perte "
                    "#5 de Nice à P1 05:00, puis temps mort de Nice à P1 04:59) — seule l'équipe en possession (ou l'une ou l'autre "
                    "après un but) peut demander un temps mort : équipe du temps mort ou chrono à vérifier."], msgs
    assert "(1er : interception #5 de Lille à P1 05:00, puis temps mort de Nice à P1 04:57)" in _msgs(
        "1,5:00,B,5,interception,,,,\n1,4:57,A,,temps_mort,,,,\n")[0]
    assert "relance réussie de la gardienne #1 de Lille" in _msgs("1,5:00,B,1,relance,reussie,,,\n1,4:58,A,,temps_mort,,,,\n")[0]
    # Perte + interception de la même action : un seul temps mort signalé.
    assert len(_msgs("1,5:00,A,5,perte,,,,\n1,5:00,B,6,interception,,,,\n1,4:59,A,,temps_mort,,,,\n")) == 1


def test_plausible_timeouts_not_flagged():
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,5:00,A,,temps_mort,,,,\n")  # même instant : ordre inconnu
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:56,A,,temps_mort,,,,\n")  # 4 s : ballon repris possible
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:59,B,6,faute,,,,\n1,4:58,A,,temps_mort,,,,\n")  # faute adverse : ballon rendu
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,5:00,B,6,faute,,,,\n1,4:59,A,,temps_mort,,,,\n")  # faute au même instant
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:59,B,6,tir,but,jeu_place,,\n1,4:58,A,,temps_mort,,,,\n")  # après un but
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:59,B,,temps_mort,,,,\n")  # temps mort de l'équipe qui a le ballon
    assert not _msgs("1,5:00,B,1,relance,ratee,,,\n1,4:59,A,,temps_mort,,,,\n")  # relance ratée : ballon disputé
    assert not _msgs("1,0:01,A,5,perte,,,,\n2,8:00,A,,temps_mort,,,,\n")  # autre période


def test_not_repeated_when_possession_check_already_flags():
    msgs = _all("1,5:10,B,,possession,perte,,,\n1,5:00,A,5,perte,,,,\n1,4:59,A,,temps_mort,,,,\n")
    assert [m for m in msgs if KEY_4J in m] and not [m for m in msgs if KEY in m], msgs


def test_timeout_right_after_own_foul_flagged_p2_1444():
    """P2-1444 : temps mort 1 à 3 s après une faute COMMISE par l'équipe du temps mort : le ballon revient à l'adversaire."""
    key = "temps mort codé pour l'équipe qui vient de commettre une faute"
    msgs = [m for m in _all("1,5:00,A,5,faute,,,,\n1,4:58,A,,temps_mort,,,,\n") if key in m]
    assert msgs == ["1 temps mort codé pour l'équipe qui vient de commettre une faute (le ballon revient à l'adversaire), sans autre "
                    "action codée entre les deux (1er : faute #5 de Nice à P1 05:00, puis temps mort de Nice à P1 04:58) — seule "
                    "l'équipe en possession (ou l'une ou l'autre après un but) peut demander un temps mort : équipe du temps mort ou "
                    "chrono à vérifier."], msgs
    assert "(1er : exclusion #5 de Nice" in [m for m in _all("1,5:00,A,5,exclusion,,,,\n1,4:59,A,,temps_mort,,,,\n") if key in m][0]
    assert "(1er : penalty concédé #5 de Nice" in [m for m in _all(
        "1,5:00,A,5,penalty_concede,,,,\n1,4:59,A,,temps_mort,,,,\n1,4:50,B,6,tir,but,penalty,,\n") if key in m][0]
    for body in ("1,5:00,A,5,exclusion,,,,\n1,5:00,B,6,exclusion,,,,\n1,4:59,A,,temps_mort,,,,\n",  # double exclusion
                 "1,5:00,A,5,faute,,,,\n1,5:00,A,,temps_mort,,,,\n",  # même instant
                 "1,5:00,A,5,faute,,,,\n1,4:59,B,,temps_mort,,,,\n",  # temps mort de l'équipe qui a le ballon
                 "1,5:00,A,5,faute,,,,\n1,4:59,B,7,perte,,,,\n1,4:58,A,,temps_mort,,,,\n"):  # perte adverse entre les deux
        assert not [m for m in _all(body) if "temps mort codé pour l'équipe qui vient de" in m], body
