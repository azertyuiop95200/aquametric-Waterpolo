"""P1-470 : journal d'actions — une joueuse désignée par son NOM seul dans un fichier et par bonnet + même nom dans un
autre : avant, deux lignes dans le tableau des joueuses (« Dupont » 1 but, « #7 Dupont » 1 tir)."""
from analytics import events, stats_export
from analytics.app_bridge import merge_csv_files

BY_NAME = "Période;Chrono;Équipe;Type;Joueuse;Issue;Gardienne\n1;7:00;A;Tir;Dupont;But;\n1;6:30;B;Tir;9;Arrêt;Durand\n"
BY_CAP = ("Période;Chrono;Équipe;Type;Bonnet;Nom;Issue;Gardienne;Nom gardienne\n"
          "1;5:00;A;Tir;7;Dupont;Arrêt;;\n1;4:00;B;Tir;9;;Arrêt;1;Durand\n")


def _merge(files):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
    assert errors == []
    return parsed, conflicts


def test_name_only_player_joined_to_cap_with_same_name():
    parsed, conflicts = _merge([("a.csv", BY_NAME), ("b.csv", BY_CAP)])
    a_shooters = {(e["joueur"], e["nom"]) for e in parsed if e["equipe"] == "A"}
    assert a_shooters == {("7", "Dupont")}
    keepers = {(e["gardienne"], e["nom_gardienne"]) for e in parsed if e["equipe"] == "B"}
    assert keepers == {("1", "Durand")}
    csv = stats_export.players_csv(events.compute(parsed))
    a_rows = [line for line in csv.splitlines()[1:] if line.startswith("Équipe A")]
    assert not any(line.startswith("Équipe A,Dupont,") for line in a_rows)  # plus de 2e ligne pour la même joueuse
    assert any(line.startswith("Équipe A,7,,,1,2,") for line in a_rows)  # 1 but, 2 tirs réunis
    assert not any(line.startswith("Équipe A,Durand,") for line in a_rows)  # gardienne reliée au bonnet 1
    assert any("relié au bonnet 7" in c for c in conflicts)


def test_name_shared_by_two_caps_not_guessed():
    parsed, conflicts = _merge([("a.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;A;Tir;Dupont;But\n"),
                                ("b.csv", "Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;5:00;A;Tir;7;Dupont;Arrêt\n"
                                          "1;4:00;A;Tir;8;Dupont;Arrêt\n")])
    assert {e["joueur"] for e in parsed} == {"Dupont", "7", "8"}
    assert any("plusieurs bonnets (7, 8)" in c for c in conflicts)


def test_other_team_same_name_not_joined():
    parsed, _ = _merge([("a.csv", "Période;Chrono;Équipe;Type;Joueuse;Issue\n1;7:00;B;Tir;Dupont;But\n"),
                        ("b.csv", "Période;Chrono;Équipe;Type;Bonnet;Nom;Issue\n1;5:00;A;Tir;7;Dupont;Arrêt\n")])
    assert {(e["equipe"], e["joueur"]) for e in parsed} == {("B", "Dupont"), ("A", "7")}


def test_files_without_names_unchanged():
    parsed, conflicts = _merge([("a.csv", "Période;Chrono;Équipe;Type;Bonnet;Issue\n1;7:00;A;Tir;7;But\n")])
    assert parsed[0]["joueur"] == "7" and not any("relié" in c for c in conflicts)
