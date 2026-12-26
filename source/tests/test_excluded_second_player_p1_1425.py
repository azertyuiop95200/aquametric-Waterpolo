"""P1-1425 : une joueuse exclue (pour le reste du match, ou pendant ses 20 s sans but ni changement de possession codé)
codée en 2e joueuse — passeuse d'un but, receveuse d'une passe, provocatrice d'une faute — passait sans un mot : les
contrôles 1 / 1a / 1b ne regardaient que la joueuse de la ligne."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation,joueur2\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if 'en 2e joueuse' in m]


THREE = "1,7:00,A,5,exclusion,,,\n1,6:00,A,5,exclusion,,,\n1,5:00,A,5,exclusion,,,\n"


def test_assist_or_drawn_foul_after_definitive_exclusion_is_flagged():
    msgs = _msgs(THREE + "1,4:00,A,7,tir,but,,5\n")
    assert len(msgs) == 1 and 'Nice #5' in msgs[0] and 'pour le reste du match' in msgs[0] and 'passe décisive' in msgs[0], msgs
    msgs = _msgs(THREE + "2,4:00,B,3,exclusion,,,5\n")
    assert len(msgs) == 1 and 'provocatrice' in msgs[0], msgs


def test_assist_or_reception_during_exclusion_window_is_flagged():
    msgs = _msgs("1,6:00,A,5,exclusion,,,\n1,5:50,A,7,tir,but,,5\n")
    assert len(msgs) == 1 and 'pendant ses 20 s' in msgs[0] and 'P1 05:50' in msgs[0], msgs
    assert _msgs("1,6:00,A,5,exclusion,,,\n1,5:50,A,7,passe,reussie,,5\n")


def test_legit_cases_not_flagged():
    # Ballon repris (tir adverse) avant la passe décisive : réentrée.
    assert not _msgs("1,6:00,A,5,exclusion,,,\n1,5:56,B,3,tir,arret,,\n1,5:45,A,7,tir,but,,5\n")
    # Après les 20 s ; tolérance de saisie de 3 s sur un but ; autre équipe (même bonnet adverse).
    assert not _msgs("1,6:00,A,5,exclusion,,,\n1,5:35,A,7,tir,but,,5\n")
    assert not _msgs("1,6:00,A,5,exclusion,,,\n1,5:42,A,7,tir,but,,5\n")
    assert not _msgs("1,6:00,A,5,exclusion,,,\n1,5:50,B,7,tir,but,,5\n")
    # Faute provoquée pendant les 20 s : son équipe a repris le ballon, réentrée probable.
    assert not _msgs("1,6:00,B,5,exclusion,,,\n1,5:50,A,3,exclusion,,,5\n")
    # Passe décisive avant la 3e faute : rien.
    assert not _msgs("1,7:00,A,5,exclusion,,,\n1,6:30,A,7,tir,but,,5\n1,6:00,A,5,exclusion,,,\n1,5:00,A,5,exclusion,,,\n")
