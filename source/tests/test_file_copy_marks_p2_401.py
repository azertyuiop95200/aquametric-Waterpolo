"""P2-401 : marques de copie (« Q2 (1).csv », « Copie de Q2 », « Copy of … ») retirées avant de lire période / équipe."""
import pytest

from analytics.app_bridge import merge_csv_files, period_from_name, team_from_name


@pytest.mark.parametrize("name, period", [
    ("Q2 (1).csv", "2"), ("Q2(3).csv", "2"), ("Copie de Q3.csv", "3"), ("Copy of Q4.xlsx", "4"),
    ("match.xlsx › Q1 (2)", "1"), ("Période 2 (1).csv", "2"),
    ("Q2.ods", "2"), ("Q3.xlsm", "3"),  # classeurs acceptés à une seule feuille
])
def test_copy_marks_do_not_hide_the_period(name, period):
    assert period_from_name(name) == period


@pytest.mark.parametrize("name", ["2 (1).csv", "(1).csv", "match (1).csv", "Copie de match.csv", "U17 - 2 (1).csv"])
def test_still_refused_without_unambiguous_period(name):
    assert period_from_name(name) is None


def test_team_from_copied_file_name():
    assert team_from_name("A (1).csv") == "A"
    assert team_from_name("B.ods") == "B"
    assert team_from_name("Copie de Nice.csv", {"nice": "B"}) == "B"


def test_copied_period_file_rows_are_read():
    csv = "chrono,equipe,type,joueur,issue\n7:00,A,tir,7,but\n6:00,B,tir,3,arret\n"
    _, events, errors, _ = merge_csv_files([("Q2 (1).csv", csv)])
    assert not errors
    assert [e["periode"] for e in events] == [2, 2]
