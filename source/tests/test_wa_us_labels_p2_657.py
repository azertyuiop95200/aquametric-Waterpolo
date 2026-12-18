"""P2-657 : technique du tir après un tiret (« Goal - Lob », « Shot - Skip - Saved », « Goal - Backhand »),
« Fastbreak » en un mot (= fast break, contre-attaque), « Defensive Exclusion » (exclusion ordinaire) et
« Simultaneous Exclusion » (= double exclusion, refus expliqué) : avant « type inconnu »."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_technique_after_dash():
    rows, errors = _merge("1,7:00,A,5,Goal - Lob,,\n1,6:00,A,5,Shot - Skip - Saved,,\n"
                          "1,5:00,B,3,Goal - Backhand,,\n1,4:00,B,4,Shot - Backhand,Missed,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['note']) for r in rows] == [
        ('tir', 'but', 'lob'), ('tir', 'arret', 'tir à rebond'), ('tir', 'but', 'revers'), ('tir', 'hors_cadre', 'revers')]


def test_fastbreak_one_word():
    rows, errors = _merge("1,7:00,A,5,Fastbreak Goal,,\n1,6:00,B,3,Fastbreak Shot,Saved,\n1,5:00,A,4,Fastbreak,Goal,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['situation']) for r in rows] == [
        ('tir', 'but', 'contre_attaque'), ('tir', 'arret', 'contre_attaque'), ('tir', 'but', 'contre_attaque')]


def test_defensive_and_simultaneous_exclusion():
    rows, errors = _merge("1,7:00,A,5,Defensive Exclusion,,\n1,6:00,B,3,Exclusion - Defensive,,\n"
                          "1,5:00,A,4,Simultaneous Exclusion,,\n")
    assert [(r['equipe'], r['joueur'], r['type']) for r in rows] == [('A', '5', 'exclusion'), ('B', '3', 'exclusion')]
    assert len(errors) == 1 and 'double exclusion' in str(errors[0])
