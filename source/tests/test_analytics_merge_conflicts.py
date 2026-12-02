from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue\n"


def test_partial_overlap_between_files_is_kept_but_flagged():
    a = HEAD + "1,07:00,A,4,tir,but\n1,05:00,B,2,tir,arret\n"
    b = HEAD + "1,7:00,A,9,tir,but\n1,05:00,B,2,tir,arret\n2,06:00,A,4,tir,hors_cadre\n"
    conflicts = []
    _, parsed, errors, dup = merge_csv_files([("a.csv", a), ("b.csv", b)], conflicts=conflicts)
    assert not errors and dup == 1                 # ligne strictement identique comptée une fois
    assert len(parsed) == 4                         # la ligne divergente n'est ni supprimée ni fusionnée
    assert len(conflicts) == 1 and "b.csv, ligne 2" in conflicts[0] and "a.csv" in conflicts[0]
    assert "P1 07:00" in conflicts[0] and "à vérifier" in conflicts[0]


def test_same_instant_inside_one_file_is_not_a_conflict():
    a = HEAD + "1,07:00,A,4,tir,but\n1,07:00,A,9,tir,arret\n"
    conflicts = []
    merge_csv_files([("a.csv", a)], conflicts=conflicts)
    assert conflicts == []


def test_conflicts_argument_is_optional():
    assert len(merge_csv_files([("a.csv", HEAD + "1,07:00,A,4,tir,but\n")])) == 4
