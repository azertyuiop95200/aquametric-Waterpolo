"""P2-1446 : passe d'une équipe 1 s après qu'elle a perdu le ballon (sa perte, interception / relance réussie / passe
réussie de l'adversaire), sans autre action codée entre les deux : rien ne le signalait. Signalé seulement."""
from analytics.app_bridge import merge_csv_files
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,\n" for p in (1, 2, 3, 4))
KEY = "après que l'équipe qui passe a perdu le ballon"


def _msgs(body):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return [m for m in checks(events, names=NAMES) if KEY in m]


def test_pass_right_after_losing_ball_flagged():
    msgs = _msgs("1,5:00,A,5,perte,,,,\n1,4:59,A,6,passe,reussie,,,8\n")
    assert msgs == ["1 passe codée 1 s après que l'équipe qui passe a perdu le ballon, sans autre action codée entre les deux (1re : "
                    "perte #5 de Nice à P1 05:00, puis passe #6 de Nice à P1 04:59) — le ballon était à l'adversaire : équipe d'une "
                    "ligne inversée ou chrono à vérifier."], msgs
    # Perte + interception adverse au même instant : une seule passe signalée.
    assert len(_msgs("1,5:00,A,5,perte,,,,\n1,5:00,B,9,interception,,,,\n1,4:59,A,6,passe,ratee,,,8\n")) == 1
    assert len(_msgs("1,5:00,B,1,relance,reussie,,,\n1,4:59,A,6,passe,reussie,,,8\n")) == 1
    assert len(_msgs("1,5:00,B,4,passe,reussie,,,2\n1,4:59,A,6,passe,reussie,,,8\n")) == 1
    msgs = _msgs("1,5:00,A,5,perte,,,,\n1,4:59,A,6,passe,reussie,,,8\n3,5:00,B,9,interception,,,,\n3,4:59,A,2,passe,ratee,,,8\n")
    assert len(msgs) == 1 and msgs[0].startswith('2 passes codées'), msgs


def test_plausible_sequences_not_flagged():
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,5:00,A,6,passe,reussie,,,8\n")  # même instant : ordre inconnu
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:58,A,6,passe,reussie,,,8\n")  # 2 s
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:59,A,6,interception,,,,\n1,4:59,A,6,passe,reussie,,,8\n")  # ballon repris
    assert not _msgs("1,5:00,B,1,relance,ratee,,,\n1,4:59,A,6,passe,reussie,,,8\n")  # relance ratée : ballon disputé
    assert not _msgs("1,5:00,B,4,passe,ratee,,,2\n1,4:59,A,6,passe,reussie,,,8\n")  # passe adverse ratée
    assert not _msgs("1,5:00,A,5,perte,,,,\n1,4:59,B,6,passe,reussie,,,8\n")  # passe de l'équipe qui récupère
    assert not _msgs("1,0:01,A,5,perte,,,,\n2,8:00,A,6,passe,reussie,,,8\n")  # autre période
