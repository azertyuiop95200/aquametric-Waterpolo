"""P2-651 : lieu de l'exclusion écrit avec elle dans la case type (catégories World Aquatics « Centre Exclusion »,
« Field Exclusion », « Exclusion - Centre », « Counterattack Exclusion », « Centre Exclusion Drawn ») : exclusion lue
(commise, ou obtenue), lieu en note, colonne situation intacte."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_committed_exclusion_with_place():
    rows, errors = _merge("1,7:00,A,5,Centre Exclusion,,\n1,6:00,B,7,Field Exclusion,,\n"
                          "1,5:00,A,3,Exclusion - Centre,,\n1,4:00,B,2,Counterattack Exclusion,,\n")
    assert errors == []
    assert [(r['equipe'], r['joueur'], r['type'], r['note']) for r in rows] == [
        ('A', '5', 'exclusion', 'exclusion au centre'), ('B', '7', 'exclusion', 'exclusion dans le champ'),
        ('A', '3', 'exclusion', 'exclusion au centre'), ('B', '2', 'exclusion', 'exclusion en contre-attaque')]
    assert all(r['situation'] != 'centre' for r in rows)


def test_drawn_exclusion_with_place_is_the_other_team_foul():
    rows, errors = _merge("2,3:00,A,9,Centre Exclusion Drawn,,\n")
    assert errors == []
    assert [(r['equipe'], r['joueur'], r['joueur2'], r['type'], r['note']) for r in rows] == [
        ('B', '', '9', 'exclusion', 'exclusion au centre')]


def test_shots_and_plain_exclusion_unchanged():
    rows, errors = _merge("1,7:00,A,5,Centre Goal,,\n1,6:00,A,5,Exclusion,,\n1,5:00,A,5,Exclusion (Centre),,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['situation'], r['note']) for r in rows] == [
        ('tir', 'but', 'centre', ''), ('exclusion', '', 'jeu_place', ''),
        ('exclusion', '', 'jeu_place', 'exclusion au centre')]  # P2-655 : parenthèse = même lecture que le tiret
