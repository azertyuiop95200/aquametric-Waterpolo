"""P2-1448 : passe (1 s) ou temps mort (1 à 3 s) de l'équipe qui vient de PERDRE le sprint d'engagement, sans autre action
codée entre les deux : la gagnante du sprint a le ballon. Rien ne le signalait. Signalé seulement."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n{p},6:00,A,3,tir,arret,jeu_place,1,\n" for p in (1, 2, 3, 4))
PASS_KEY = "après que l'équipe qui passe a perdu le ballon"
TO_KEY = "vient de perdre le sprint"


def _msgs(body, key):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + body + BASE).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return [m for m in checks(events, names=NAMES) if key in m]


def test_pass_or_timeout_after_lost_sprint_flagged():
    msgs = _msgs("1,8:00,A,5,sprint,gagne,,,\n1,7:59,B,6,passe,reussie,,,8\n", PASS_KEY)
    assert msgs == ["1 passe codée 1 s après que l'équipe qui passe a perdu le ballon, sans autre action codée entre les deux (1re : "
                    "sprint gagné #5 de Nice à P1 08:00, puis passe #6 de Lille à P1 07:59) — le ballon était à l'adversaire : "
                    "équipe d'une ligne inversée ou chrono à vérifier."], msgs
    assert len(_msgs("3,8:00,B,5,sprint,,,,\n3,7:59,A,6,passe,ratee,,,8\n", PASS_KEY)) == 1  # issue vide = gagné
    msgs = _msgs("1,8:00,A,5,sprint,gagne,,,\n1,7:58,B,6,temps_mort,,,,\n", TO_KEY)
    assert msgs and msgs[0].startswith("1 temps mort codé pour l'équipe qui vient de perdre le sprint (le ballon est à "
                                       "l'adversaire), sans autre action codée entre les deux (1er : sprint gagné #5 de Nice"), msgs


def test_plausible_sequences_not_flagged():
    assert not _msgs("1,8:00,A,5,sprint,gagne,,,\n1,7:59,A,6,passe,reussie,,,8\n", PASS_KEY)  # passe de la gagnante
    assert not _msgs("1,8:00,A,5,sprint,gagne,,,\n1,8:00,B,6,passe,reussie,,,8\n", PASS_KEY)  # même instant
    assert not _msgs("1,8:00,A,5,sprint,gagne,,,\n1,7:58,B,6,passe,reussie,,,8\n", PASS_KEY)  # 2 s
    assert not _msgs("1,8:00,A,5,sprint,gagne,,,\n1,7:59,A,5,perte,,,,\n1,7:58,B,6,passe,reussie,,,8\n", PASS_KEY)  # perte entre
    assert not _msgs("1,8:00,A,5,sprint,gagne,,,\n1,7:58,A,6,temps_mort,,,,\n", TO_KEY)  # temps mort de la gagnante
    assert not _msgs("1,8:00,A,5,sprint,gagne,,,\n1,7:56,B,6,temps_mort,,,,\n", TO_KEY)  # 4 s
