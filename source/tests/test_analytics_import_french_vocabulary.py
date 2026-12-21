"""P2-113 : écritures françaises de feuilles de club traduites sans ambiguïté ; les ambiguës restent refusées."""
import pytest

from analytics import app_bridge


def _import(type_value, issue=""):
    text = f"periode;chrono;equipe;joueur;type;issue\n1;7:00;A;5;{type_value};{issue}\n"
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode("utf-8"))])
    return [(r["type"], r["issue"], r["equipe"]) for r in rows], errors


@pytest.mark.parametrize("type_value,issue,expected", [
    ("Tir non cadré", "", ("tir", "hors_cadre", "A")),
    ("Tir à côté", "", ("tir", "hors_cadre", "A")),
    ("But marqué", "", ("tir", "but", "A")),
    ("Bloc", "", ("contre", "", "A")),
    ("Tir", "Non cadré", ("tir", "hors_cadre", "A")),
    ("Tir", "Marqué", ("tir", "but", "A")),
    ("Exclusion définitive", "", ("exclusion", "", "A")),
])
def test_unambiguous_french_words_are_translated(type_value, issue, expected):
    rows, errors = _import(type_value, issue)
    assert errors == [] and rows == [expected]


@pytest.mark.parametrize("type_value,issue", [
    ("Tir cadré", ""),          # but ou arrêt ?
    ("Tir", "Raté"),            # arrêt ou hors cadre ?
    ("Ballon récupéré", ""),    # interception ou rebond ?
    ("Remplacement", ""),       # entrée ou sortie ?
    ("Tir non cadré", "But"),   # contradiction
])
def test_ambiguous_or_contradictory_words_stay_rejected(type_value, issue):
    rows, errors = _import(type_value, issue)
    assert rows == [] and len(errors) == 1
