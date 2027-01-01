"""P3-2483 : date du match écrite avec le mois en lettres (« Date : samedi 12 octobre 2024 », « Match date, October 12,
2024 ») dans la ligne de titre d'un fichier importé : jamais lue (seulement « 12/10/2024 » ou « 2024-10-12 ») — règles
actuelles supposées sans un mot pour un match d'avant juillet 2025."""
import datetime
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.rules import file_match_date, parse_match_date

D = datetime.date(2024, 10, 12)


def test_named_months_french_and_english():
    for text in ("12 octobre 2024", "samedi 12 oct. 2024", "12 Octobre 2024", "October 12, 2024", "12 October 2024",
                 "Saturday, October 12th, 2024"):
        assert parse_match_date(text) == D, text
    assert parse_match_date("1er mars 2025") == datetime.date(2025, 3, 1)
    assert parse_match_date("12 décembre 2024") == datetime.date(2024, 12, 12)
    assert parse_match_date("12 août 2024") == datetime.date(2024, 8, 12)
    for text in ("12 foo 2024", "12 mai", "samedi", "31 février 2024"):
        assert parse_match_date(text) is None, text


def test_labelled_title_line_with_named_month():
    assert file_match_date("Feuille de match\nDate : samedi 12 octobre 2024\nperiode,chrono\n") == D
    assert file_match_date("Match date;October 12 2024\n") == D
    assert file_match_date("Date du match;12 octobre 2024;;\n") == D
    assert file_match_date("Date : inconnue\nDate du match : 12/10/2024\n") == D  # ligne illisible : on continue
    assert file_match_date("Export du 12 octobre 2024\n") is None  # non étiquetée : jamais devinée
