"""P2-1431 : codage — gardienne d'un tir (colonne « gardienne ») codée avec un bonnet de joueuse de champ : signalée « à
vérifier » quand c'est sûr (gardienne 1 / 13 / 15 aussi codée pour la même équipe, ou ≥ 3 bonnets de champ) ; rien corrigé.
Avant : la « gardienne #7 » apparaissait sans un mot dans le tableau des gardiennes."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1\n{p},7:00,B,4,tir,hors_cadre,jeu_place,\n" for p in (1, 2, 3, 4))


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation,gardienne\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if "gardienne codée avec" in m]


def test_field_cap_keeper_flagged_next_to_regular_keeper():
    msgs = _msgs(BASE + "1,5:00,A,5,tir,arret,jeu_place,7\n1,4:00,A,6,tir,but,jeu_place,7\n")
    assert len(msgs) == 1 and msgs[0].startswith("Lille : gardienne codée avec un bonnet de joueuse de champ (#7 (2 tirs))"), msgs
    assert "à vérifier" in msgs[0]


def test_three_field_caps_flagged_without_regular_keeper():
    body = "".join(f"{p},7:00,B,4,tir,hors_cadre,jeu_place,\n" for p in (1, 2, 3, 4))
    body += "1,5:00,A,5,tir,arret,jeu_place,2\n2,4:00,A,6,tir,but,jeu_place,4\n3,4:00,A,6,tir,arret,jeu_place,6\n"
    msgs = _msgs(body)
    assert len(msgs) == 1 and "des bonnets de joueuse de champ (#2 (1 tir), #4 (1 tir), #6 (1 tir))" in msgs[0], msgs


def test_regular_or_uncertain_keepers_not_flagged():
    assert not _msgs(BASE + "1,5:00,A,5,tir,arret,jeu_place,13\n2,5:00,A,5,tir,but,jeu_place,15\n")
    # Une seule gardienne « #2 », aucune 1 / 13 : numérotation propre à la compétition possible.
    body = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,2\n{p},7:00,B,4,tir,hors_cadre,jeu_place,\n" for p in (1, 2, 3, 4))
    assert not _msgs(body)
    # Gardienne #7 de Lille et gardienne #1 de Nice : équipes différentes, rien.
    assert not _msgs(BASE.replace(",A,3,tir,arret,jeu_place,1", ",A,3,tir,arret,jeu_place,7").replace("B,4,tir,hors_cadre,jeu_place,", "B,4,tir,arret,jeu_place,1"))
