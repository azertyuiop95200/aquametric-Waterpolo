"""P1-288 : case Excel au format heure contenant une valeur non finie ou démesurée.

Avant : « inf » / 1e400 dans la colonne minutes d'une feuille de totaux levait OverflowError (erreur 500 de l'import)
et 1e300 dans la colonne chrono devenait le chrono « 00:00 » (fraction de jour perdue) : une valeur inventée.
Maintenant le texte brut est gardé et la validation le refuse comme toute case illisible."""
from analytics import app_bridge, box_score
from analytics.xlsx_import import xlsx_sheets

from tests.test_analytics_xlsx_playing_time import _book


def test_non_finite_playing_time_no_longer_crashes_and_is_refused():
    for value in ("inf", "1e400"):
        raw = _book([["joueuse", "equipe", "buts", "minutes"], ["Anna", "A", 2, ("t", value)]], 21)
        text = xlsx_sheets(raw)[0][1]  # avant : OverflowError
        rows, errors = box_score.parse_files([("f.xlsx", text)])
        assert rows == []
        assert errors and "min" in errors[0]


def test_huge_time_value_in_chrono_is_not_turned_into_00_00():
    raw = _book([["periode", "chrono", "equipe", "joueuse", "action"], [1, ("t", "1e300"), "A", "7", "but"]], 21)
    text = xlsx_sheets(raw)[0][1]
    assert "00:00" not in text
    _, lines, errors, _ = app_bridge.merge_csv_files([("f.xlsx", raw)])[:4]
    assert lines == []
    assert errors and "chrono" in errors[0]


def test_ordinary_time_value_still_converted():
    raw = _book([["periode", "chrono", "equipe", "joueuse", "action"], [1, ("t", 330 / 86400), "A", "7", "but"]], 21)
    assert "05:30" in xlsx_sheets(raw)[0][1]
