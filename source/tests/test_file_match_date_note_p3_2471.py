"""P3-2471 : date du match écrite dans le fichier importé (ligne de titre « Date : 12/10/2024 », clé « date » d'un
JSON) alors que le match n'a pas de date : les règles actuelles (exclusion 18 s, possession 28 s) étaient supposées
sans un mot pour un match d'avant juillet 2025. La date n'est jamais appliquée seule (ce peut être celle de l'export) :
elle est dite dans les points à vérifier de l'import."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.rules import file_match_date
from tests.test_result_page_rejected_rows_p2_796 import ACTIONS

GOOD = ACTIONS.replace(",rate", ",arret")


def test_file_match_date_reads_labelled_lines_only():
    import datetime
    assert file_match_date("Feuille de match\nDate : 12/10/2024\n" + GOOD) == datetime.date(2024, 10, 12)
    assert file_match_date(b"Date du match;2024-10-12;;\n" + GOOD.encode()) == datetime.date(2024, 10, 12)
    assert file_match_date('{"match": {"date": "2024-03-02"}, "events": []}') == datetime.date(2024, 3, 2)
    assert file_match_date("Export du 12/10/2024\n" + GOOD) is None  # non étiquetée : jamais devinée
    assert file_match_date("periode,chrono,date\n1,07:00,12/10/2024\n") is None
    assert file_match_date(b"PK\x03\x04Date : 12/10/2024") is None


def _import(text, match_date=""):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2471-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("a.csv", text.encode(), "text/csv"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice", "match_date": match_date})
    assert r.status_code == 200, r.text
    return r.text.replace("&#x27;", "'")


def test_old_file_date_said_not_applied():
    html = _import("Feuille de match\nDate : 12/10/2024\n" + GOOD)
    assert ("date écrite dans « a.csv » : 12/10/2024, antérieure à juillet 2025 — non appliquée (peut être celle de "
            "l'export) : si c'est la date du match, la renseigner sur le match") in html


def test_no_note_when_match_dated_or_recent_date():
    assert "date écrite dans" not in _import("Date : 12/10/2024\n" + GOOD, match_date="2024-10-12")
    assert "date écrite dans" not in _import("Date : 12/10/2026\n" + GOOD)


def test_old_date_in_workbook_title_row():
    from fastapi.testclient import TestClient
    from main import app
    from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx
    raw = _xlsx([("Feuil1", [["Date", "12/10/2024"], ["periode", "chrono", "equipe", "joueur", "type", "issue"],
                             ["1", "07:00", "A", "4", "tir", "but"], ["1", "06:00", "B", "5", "tir", "arret"]])])
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2471x-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.xlsx", raw, "application/octet-stream"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"})
    assert r.status_code == 200, r.text
    assert "date écrite dans « m.xlsx » : 12/10/2024, antérieure à juillet 2025" in r.text.replace("&#x27;", "'")
