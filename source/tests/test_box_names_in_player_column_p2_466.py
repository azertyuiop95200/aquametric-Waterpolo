"""P2-466 : feuille de totaux dont la colonne « Player » / « Joueuse » / « Spieler » (sans colonne bonnet) contient des
NOMS, ou dont la colonne nom a un en-tête long (« Nom de la joueuse », « Player Name », « Full name », « Athlete »).

Avant : le nom était pris pour un bonnet (« bonnet Dupont », nom vide), jamais relié à la même joueuse écrite avec
bonnet + nom dans un autre fichier (buts comptés deux fois) ; les en-têtes longs faisaient refuser toute la feuille."""
import pytest

from analytics import box_score


@pytest.mark.parametrize("header", ["Player", "Joueuse", "Spieler", "Jugadora", "Giocatrice", "Igrač", "Játékos",
                                    "Nom de la joueuse", "Player Name", "Full name", "Athlete", "Nom et prénom"])
def test_names_are_names_not_caps(header):
    text = f"Equipe;{header};Buts\nA;Dupont Marie;2\nA;Martin;1\n"
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([("f.csv", text)])
    assert errors == []
    assert [(r["joueur"], r["nom"]) for r in rows] == [("Dupont Marie", "Dupont Marie"), ("Martin", "Martin")]


def test_player_column_name_joined_to_cap_and_name_in_other_file():
    rows, errors = box_score.parse_files([("a.csv", "Team;Player;Goals\nA;Dupont;2\n"),
                                          ("b.csv", "Equipe;Bonnet;Nom;Buts;Exclusions\nA;7;Dupont;2;1\n")])
    assert errors == []
    assert box_score.team_totals(rows)["A"]["buts"] == 2  # pas 4
    assert [(r["joueur"], r["nom"], r["exclusions"]) for r in rows] == [("7", "Dupont", 1)]


@pytest.mark.parametrize("cap", ["7", "#7", "07", "1A", "N°4"])
def test_caps_in_player_column_stay_caps(cap):
    rows, errors = box_score.parse_files([("f.csv", f"Equipe;Player;Buts\nA;{cap};2\n")])
    assert errors == [] and rows[0]["nom"] == "" and any(c.isdigit() for c in rows[0]["joueur"])


def test_cap_and_player_columns_unchanged():
    rows, errors = box_score.parse_files([("f.csv", "Equipe;Cap;Player;Goals\nA;7;Dupont;2\n")])
    assert errors == [] and (rows[0]["joueur"], rows[0]["nom"]) == ("7", "Dupont")
