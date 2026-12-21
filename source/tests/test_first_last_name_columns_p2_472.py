"""P2-472 : colonnes « Nom » + « Prénom » séparées réunies en « Prénom Nom » (journal d'actions et feuille de totaux).
Avant : seul le nom de famille lu, « Prénom » listée non lue — deux sœurs de la même équipe confondues."""
from analytics import box_score
from analytics.app_bridge import _file_rows, join_first_last, merge_csv_files


def _merge(files):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
    assert errors == []
    return parsed, conflicts


def test_join_first_last():
    assert join_first_last("Marie", "Dupont") == "Marie Dupont"
    assert join_first_last("", "Dupont") == "Dupont"
    assert join_first_last("Marie", "") == "Marie"
    assert join_first_last("Marie", "Dupont Marie") == "Dupont Marie"  # prénom déjà dans le nom : pas répété


def test_journal_sisters_not_merged():
    parsed, _ = _merge([("j.csv", "Période;Chrono;Équipe;Type;Nom;Prénom;Issue\n"
                                  "1;7:00;A;Tir;Dupont;Marie;But\n1;6:00;A;Tir;Dupont;Lea;Arrêt\n")])
    assert sorted(e["joueur"] for e in parsed) == ["Lea Dupont", "Marie Dupont"]


def test_journal_cap_with_first_last_names():
    parsed, _ = _merge([("j.csv", "Période;Chrono;Équipe;Type;Bonnet;Last name;First name;Issue\n"
                                  "1;7:00;A;Tir;7;Dupont;Marie;But\n")])
    assert (parsed[0]["joueur"], parsed[0]["nom"]) == ("7", "Marie Dupont")


def test_journal_first_name_column_not_listed_unread():
    ignored = []
    _file_rows("Période;Chrono;Équipe;Type;Bonnet;Nachname;Vorname;Issue\n1;7:00;A;Tir;7;Dupont;Marie;But\n",
               ignored=ignored)
    assert not any("Vorname" in i or "Nachname" in i for i in ignored)
    parsed, _ = _merge([("j.csv", "Période;Chrono;Équipe;Type;Bonnet;Nachname;Vorname;Issue\n"
                                  "1;7:00;A;Tir;7;Dupont;Marie;But\n")])
    assert parsed[0]["nom"] == "Marie Dupont"


def test_journal_joined_with_other_file_in_other_order():
    parsed, _ = _merge([("a.csv", "Période;Chrono;Équipe;Type;Nom;Prénom;Issue\n1;7:00;A;Tir;Dupont;Marie;But\n"),
                        ("b.csv", "Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;5:00;A;Tir;7;DUPONT Marie;Arrêt\n")])
    assert {e["joueur"] for e in parsed} == {"7"}


def test_box_sheet_first_last_names():
    rows, errors = box_score.parse_files([("b.csv", "Equipe;Bonnet;Nom;Prénom;Buts\nA;7;Dupont;Marie;2\n"
                                                    "A;8;Dupont;Lea;1\n")])
    assert errors == []
    assert [(r["joueur"], r["nom"], r["buts"]) for r in rows] == [("7", "Marie Dupont", 2), ("8", "Lea Dupont", 1)]


def test_box_sheet_name_only_sisters():
    rows, errors = box_score.parse_files([("b.csv", "Equipe;Apellido;Nombre;Goles\nA;Dupont;Marie;2\n"
                                                    "A;Dupont;Lea;1\n")])
    assert errors == []
    assert sorted(r["nom"] for r in rows) == ["Lea Dupont", "Marie Dupont"]


def test_box_sheet_single_name_column_unchanged():
    rows, errors = box_score.parse_files([("b.csv", "Equipe;Bonnet;Nom;Buts\nA;7;Dupont;2\n")])
    assert errors == [] and rows[0]["nom"] == "Dupont"
