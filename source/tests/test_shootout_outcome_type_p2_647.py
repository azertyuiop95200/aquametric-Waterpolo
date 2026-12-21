"""P2-647 : tir de la séance de tirs au but + issue dans la même case de type (« Shootout Goal », « Shootout Missed »,
« Tir au but arrêté »). Situation tirs_au_but hors période TAB : même règle que la colonne situation (P1-266 : gardé
hors score et signalé s'il précède la fin du match)."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_shootout_shot_and_outcome_in_type_cell():
    rows, errors = _merge("SO,,A,6,Shootout Goal,,\nSO,,B,7,Shootout Missed,,\nTAB,,B,8,Tir au but arrêté,,\n")
    assert errors == []
    assert [(r['periode'], r['type'], r['issue'], r['situation']) for r in rows] == [
        (9, 'tir', 'but', 'tirs_au_but'), (9, 'tir', 'hors_cadre', 'tirs_au_but'), (9, 'tir', 'arret', 'tirs_au_but')]


def test_shootout_type_contradicted_or_without_outcome_is_refused():
    rows, errors = _merge("SO,,A,9,Shootout Goal,Saved,\nSO,,A,9,Shootout,,\nSO,,A,9,Shootout Goal,,jeu_place\n")
    assert rows == [] and len(errors) == 3
