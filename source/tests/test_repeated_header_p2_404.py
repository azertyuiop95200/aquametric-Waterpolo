"""P2-404 : en-tête RÉPÉTÉ au milieu d'un fichier de stats (exports Q1, Q2… collés bout à bout dans un seul CSV) et
lignes de TOTAUX. Avant : l'en-tête répété était rejeté « periode illisible « periode » », une colonne drapeau
(« PowerPlay » 1 / 0) n'était plus lue à cause de lui (buts de supériorité comptés en jeu placé, sans le dire), un bloc
aux colonnes réordonnées était lu dans les mauvaises colonnes, et une ligne « Total » était refusée « periode illisible »."""
from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,bonnet,type,issue,situation\n"


def _merge(text):
    csv, _rows, errs, _dup = merge_csv_files([("m.csv", text.encode())])[:4]
    return [line.split(",")[:7] for line in csv.splitlines()[1:]], errs


def test_same_header_repeated_is_skipped_silently():
    for again in (H, H.upper(), H.replace("periode", "Période")):
        rows, errs = _merge(H + "1,7:00,A,5,tir,but,\n" + again + "2,6:00,B,4,tir,but,\n")
        assert errs == [], (again, errs)
        assert [r[:3] for r in rows] == [["1", "7:00", "A"], ["2", "6:00", "B"]]


def test_repeated_header_does_not_hide_flag_column():
    hf = "periode,chrono,equipe,bonnet,type,issue,PowerPlay\n"
    rows, errs = _merge(hf + "1,7:00,A,5,tir,but,1\n" + hf + "2,6:00,B,4,tir,but,0\n")
    assert errs == []
    assert rows[0][6] == "superiorite" and rows[1][6] == ""


def test_reordered_block_is_read_in_its_own_column_order():
    h2 = "equipe,periode,chrono,bonnet,type,issue,situation\n"
    rows, errs = _merge(H + "1,7:00,A,5,tir,but,\n" + h2 + "B,2,6:00,4,tir,but,\n" + H + "3,5:00,A,6,tir,arret,\n")
    assert errs == []
    assert rows == [["1", "7:00", "A", "5", "tir", "but", ""], ["2", "6:00", "B", "4", "tir", "but", ""],
                    ["3", "5:00", "A", "6", "tir", "arret", ""]]


def test_block_with_other_columns_is_refused_with_reason_never_realigned():
    h3 = "periode,chrono,equipe,type,issue\n"  # pas de colonne bonnet : les valeurs seraient décalées
    rows, errs = _merge(H + "1,7:00,A,5,tir,but,\n" + h3 + "2,6:00,B,tir,but\n2,5:00,B,tir,arret\n"
                        + H + "3,4:00,A,6,tir,but,\n")
    assert [r[:2] for r in rows] == [["1", "7:00"], ["3", "4:00"]]
    assert len(errs) == 2 and all("en-tête répété ligne 3" in e and "fichier séparé" in e for e in errs), errs


def test_total_rows_refused_with_clear_reason():
    rows, errs = _merge(H + "1,7:00,A,5,tir,but,\nTotal,,,,,,\nTOTAUX,,,,3,,\nSous-total,,A,,2,,\n")
    assert len(rows) == 1
    assert len(errs) == 3 and all("ligne de totaux" in e and "illisible" not in e for e in errs), errs


def test_a_data_row_is_never_taken_for_a_header():
    rows, errs = _merge(H + "1,7:00,A,5,tir,but,\n2,6:00,B,4,tir,but,superiorite\n")
    assert len(rows) == 2 and errs == []
