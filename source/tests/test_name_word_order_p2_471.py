"""P2-471 : rapprochement des noms de joueuses insensible à l'ordre des mots, à la casse et à la virgule de liste
(« Marie Dupont » = « DUPONT Marie » = « Dupont, Marie »), sans initiale devinée (« Dupont M. » reste à part)."""
from analytics import box_score, events, stats_export
from analytics.app_bridge import merge_csv_files, person_key

NAMES = {"A": "Metz", "B": "Nice"}


def _merge(files):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
    assert errors == []
    return parsed, conflicts


def test_person_key():
    assert person_key("Marie Dupont") == person_key("DUPONT Marie") == person_key("Dupont, Marie") == "dupont marie"
    assert person_key("Dupont M.") != person_key("Dupont Marie")
    assert person_key("Jean-Pierre Élodie") == person_key("élodie jean pierre")
    assert person_key("") == ""


def test_journal_name_only_joined_to_cap_in_other_word_order():
    parsed, conflicts = _merge([
        ("a.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;A;Tir;Marie Dupont;But\n"),
        ("b.csv", "Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;5:00;A;Tir;7;DUPONT Marie;Arrêt\n")])
    assert {e["joueur"] for e in parsed} == {"7"}
    assert any("relié au bonnet 7" in c for c in conflicts)


def test_journal_name_only_spellings_unified():
    parsed, conflicts = _merge([
        ("a.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;A;Tir;Marie Dupont;But\n"),
        ("b.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;5:00;A;Tir;Dupont, Marie;Arrêt\n")])
    assert {e["joueur"] for e in parsed} == {"Marie Dupont"}
    csv = stats_export.players_csv(events.compute(parsed))
    a_rows = [line for line in csv.splitlines()[1:] if line.startswith("Équipe A")]
    assert len(a_rows) == 1 and a_rows[0].startswith("Équipe A,Marie Dupont,")
    assert any("réuni avec « Marie Dupont »" in c for c in conflicts)


def test_initial_not_guessed_in_journal():
    parsed, conflicts = _merge([
        ("a.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;A;Tir;Dupont M.;But\n"),
        ("b.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;5:00;A;Tir;Dupont Marie;Arrêt\n")])
    assert {e["joueur"] for e in parsed} == {"Dupont M.", "Dupont Marie"}
    assert not any("réuni" in c for c in conflicts)


def test_same_cap_name_in_other_order_is_not_a_conflict():
    _, conflicts = _merge([
        ("a.csv", "Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;7:00;A;Tir;7;Marie Dupont;But\n"),
        ("b.csv", "Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;5:00;A;Tir;7;DUPONT Marie;Arrêt\n")])
    assert not any("nommé" in c for c in conflicts)


def test_box_sheets_name_only_in_other_order_merged():
    rows, errors = box_score.parse_files([("a.csv", "Equipe;Nom;Buts\nA;Marie Dupont;2\n"),
                                          ("b.csv", "Equipe;Nom;Exclusions\nA;DUPONT Marie;1\n")])
    assert errors == []
    a_rows = [r for r in rows if r["equipe"] == "A"]
    assert len(a_rows) == 1 and a_rows[0]["buts"] == 2 and a_rows[0]["exclusions"] == 1


def test_box_name_only_joined_to_cap_in_other_order():
    rows, errors = box_score.parse_files([("a.csv", "Equipe;Nom;Buts\nA;Marie Dupont;2\n"),
                                          ("b.csv", "Equipe;Bonnet;Nom;Exclusions\nA;7;Dupont Marie;1\n")])
    assert errors == []
    assert [(r["joueur"], r.get("buts"), r.get("exclusions")) for r in rows] == [("7", 2, 1)]


def test_box_compare_with_coding_in_other_order():
    ev, _ = _merge([("j.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;A;Tir;Marie Dupont;But\n")])
    rows, _ = box_score.parse_files([("b.csv", "Equipe;Bonnet;Nom;Buts;Tirs\nA;7;DUPONT Marie;1;1\n")])
    assert box_score.compare_with_coding(rows, ev, NAMES) == []
