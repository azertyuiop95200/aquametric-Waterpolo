"""P2-1433 : une relance (action de gardienne) codée pour une joueuse de champ n'était pas signalée ; même règle « sûre »
que P2-1431 (gardienne 1 / 13 / 15 aussi codée pour l'équipe, ou ≥ 3 bonnets de champ). Rien corrigé."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1\n{p},7:00,B,4,tir,hors_cadre,jeu_place,\n" for p in (1, 2, 3, 4))


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation,gardienne\n" + BASE + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if "gardienne codée avec" in m]


def test_relance_by_field_cap_flagged():
    msgs = _msgs("1,6:00,B,7,relance,reussie,,\n2,6:00,B,7,relance,ratee,,\n")
    assert len(msgs) == 1 and msgs[0].startswith("Lille : gardienne codée avec un bonnet de joueuse de champ (#7 (2 relances))"), msgs
    assert "relance" in msgs[0] and "à vérifier" in msgs[0]


def test_relance_and_shot_counted_together():
    msgs = _msgs("1,6:00,B,7,relance,reussie,,\n1,5:00,A,5,tir,arret,jeu_place,7\n")
    assert len(msgs) == 1 and "(#7 (1 tir, 1 relance))" in msgs[0], msgs


def test_regular_keeper_relances_not_flagged():
    assert not _msgs("1,6:00,B,1,relance,reussie,,\n2,6:00,B,13,relance,ratee,,\n")
    # Relance « #7 » de Nice, gardienne #1 seulement codée pour Lille : équipes différentes, une seule : rien.
    assert not _msgs("1,6:00,A,7,relance,reussie,,\n")
