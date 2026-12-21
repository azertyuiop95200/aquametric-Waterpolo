"""P2-467 : écarts feuille de totaux ↔ codage quand l'une désigne les joueuses par bonnet + nom et l'autre par le nom
seul. Avant : « #7 : 1 but sur la feuille, 0 dans le codage » pour chaque joueuse (faux écarts)."""
from analytics import box_score
from analytics.app_bridge import merge_csv_files

NAMES = {"A": "Metz", "B": "Nice"}


def _events(text):
    _, parsed, errors, _ = merge_csv_files([("j.csv", text)])
    assert errors == []
    return parsed


def test_journal_by_names_matches_sheet_with_caps_and_names():
    ev = _events("Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;A;Tir;Dupont;But\n1;6:00;A;Tir;Martin;Arrêt\n")
    rows, _ = box_score.parse_files([("b.csv", "Equipe;Bonnet;Nom;Buts;Tirs\nA;7;Dupont;1;1\nA;9;Martin;0;1\n")])
    assert box_score.compare_with_coding(rows, ev, NAMES) == []


def test_real_gap_still_reported_by_name():
    ev = _events("Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;A;Tir;Dupont;But\n1;6:00;A;Tir;Martin;Arrêt\n")
    rows, _ = box_score.parse_files([("b.csv", "Equipe;Bonnet;Nom;Buts;Tirs\nA;7;Dupont;2;2\nA;9;Martin;0;1\n")])
    gaps = box_score.compare_with_coding(rows, ev, NAMES)
    assert "Metz #7 : 2 buts sur la feuille, 1 dans le codage." in gaps


def test_journal_by_caps_and_names_matches_name_only_sheet():
    ev = _events("Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;7:00;A;Tir;7;Dupont;But\n1;6:00;A;Tir;9;Martin;Arrêt\n")
    rows, _ = box_score.parse_files([("b.csv", "Equipe;Nom;Buts;Tirs\nA;Dupont;1;1\nA;Martin;0;1\n")])
    assert box_score.compare_with_coding(rows, ev, NAMES) == []


def test_cap_rows_unchanged():
    ev = _events("Période;Chrono;Équipe;Type;Bonnet;Issue\n1;7:00;A;Tir;7;But\n1;6:00;A;Tir;9;Arrêt\n")
    rows, _ = box_score.parse_files([("b.csv", "Equipe;Bonnet;Buts;Tirs\nA;7;1;1\nA;9;1;1\n")])
    assert box_score.compare_with_coding(rows, ev, NAMES) == ["Metz : 2 buts sur la feuille importée, 1 dans le codage.",
                                                              "Metz #9 : 1 but sur la feuille, 0 dans le codage."]


def test_name_given_to_another_cap_in_coding_not_guessed():
    ev = _events("Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;7:00;A;Tir;9;Dupont;But\n1;6:00;A;Tir;9;Dupont;Arrêt\n")
    rows, _ = box_score.parse_files([("b.csv", "Equipe;Bonnet;Nom;Buts;Tirs\nA;7;Dupont;1;2\n")])
    gaps = box_score.compare_with_coding(rows, ev, NAMES)
    assert not any("#7" in g for g in gaps)  # bonnet 7 / bonnet 9 pour « Dupont » : comparaison sautée
