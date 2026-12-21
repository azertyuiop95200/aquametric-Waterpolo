"""P2-468 : en-têtes de nom composés (« Nom et prénom », « Nombre y apellidos », « Name of player », « Joueuse (nom) »,
« Player's name »…) : avant, « colonne non lue » dans le journal d'actions (but sans buteuse) et feuille de totaux
refusée en bloc."""
import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files

HEADERS = ["Nom et prénom", "Prénom et nom", "Nombre y apellidos", "Name of player", "Joueuse (nom)",
           "Player's name", "Player (name)"]


@pytest.mark.parametrize("header", HEADERS)
def test_event_journal_reads_compound_name_header(header):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("j.csv", f"Période;Chrono;Équipe;Type;{header};Issue\n"
                                                      "1;7:00;A;Tir;Dupont Marie;But\n")], conflicts=conflicts)
    assert errors == [] and conflicts == []
    assert parsed[0]["joueur"] == "Dupont Marie"


@pytest.mark.parametrize("header", HEADERS)
def test_event_journal_compound_name_next_to_cap(header):
    _, parsed, errors, _ = merge_csv_files([("j.csv", f"Période;Chrono;Équipe;Type;Bonnet;{header};Issue\n"
                                                      "1;7:00;A;Tir;7;Dupont Marie;But\n")])
    assert errors == [] and (parsed[0]["joueur"], parsed[0]["nom"]) == ("7", "Dupont Marie")


@pytest.mark.parametrize("header", HEADERS)
def test_box_score_reads_compound_name_header(header):
    text = f"Equipe;Bonnet;{header};Buts\nA;7;Dupont Marie;2\n"
    rows, errors = box_score.parse_files([("f.csv", text)])
    assert errors == [] and (rows[0]["joueur"], rows[0]["nom"]) == ("7", "Dupont Marie")
    rows, errors = box_score.parse_files([("f.csv", f"Equipe;{header};Buts\nA;Dupont Marie;2\n")])
    assert errors == [] and rows[0]["nom"] == "Dupont Marie"
