"""P1-153 : bonnet et nom écrits dans la même case (« 7 Dupont », « Dupont (7) »)."""
from analytics import app_bridge, box_score, events


def test_event_log_cap_and_name_cell_merges_with_plain_cap():
    text = ("periode;chrono;equipe;joueur;type;issue;joueur2\n"
            "1;7:00;A;7 Dupont;tir;but;#3 - Martin\n"
            "1;6:00;A;7;tir;but;3\n"
            "2;5:00;A;Dupont (7);tir;arret;\n"
            "2;4:00;A;Dupont #7;tir;but;\n")
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    assert errors == []
    assert {r["joueur"] for r in rows} == {"7"} and {r["joueur2"] for r in rows} == {"3", ""}
    stats = events.compute(rows)
    assert stats["joueuses"][("A", "7")]["buts"] == 3


def test_ambiguous_writings_are_left_as_written():
    for cell in ("Dupont 7", "12 B", "Martin", "7.5", "Équipe 7"):
        assert app_bridge._cap_label(cell) == cell


def test_split_cap_name():
    assert app_bridge.split_cap_name("07. Marie Curie") == ("7", "Marie Curie")
    assert app_bridge.split_cap_name("Dupont (#7)") == ("7", "Dupont")
    assert app_bridge.split_cap_name("Dupont #7") == ("7", "Dupont")
    assert app_bridge.split_cap_name("#4") == ("4", "")


def test_box_score_cap_and_name_cell_keeps_the_name():
    rows, errors = box_score.parse_files([("f.csv", "equipe;joueur;buts;tirs\nA;7 Dupont;2;4\nA;Martin (5);1;3\n")])
    assert errors == []
    assert [(r["joueur"], r["nom"]) for r in rows] == [("7", "Dupont"), ("5", "Martin")]


def test_box_score_name_column_wins_over_name_in_cap_cell():
    rows, errors = box_score.parse_files([("f.csv", "equipe;joueur;nom;buts\nA;7 Dupont;Dupont Anne;2\n")])
    assert errors == [] and (rows[0]["joueur"], rows[0]["nom"]) == ("7", "Dupont Anne")
