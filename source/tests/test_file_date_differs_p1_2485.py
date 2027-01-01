"""P1-2485 : match daté (02/11/2025), fichier importé dont la ligne de titre porte une autre date (« Date : 12/10/2024 ») :
un fichier d'un autre match glissé parmi plusieurs passait sans un mot. Dit dans les points à vérifier, rien n'est changé."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from tests.test_result_page_rejected_rows_p2_796 import ACTIONS

GOOD = ACTIONS.replace(",rate", ",arret")


def _import(files, match_date):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2485-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", (n, x.encode(), "text/csv")) for n, x in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice", "match_date": match_date})
    assert r.status_code == 200, r.text
    return r.text.replace("&#x27;", "'")


def test_other_date_said_for_dated_match():
    html = _import([("a.csv", "Date : 12/10/2024\n" + GOOD)], "2025-11-02")
    assert ("date écrite dans « a.csv » : 12/10/2024, différente de la date du match (02/11/2025) — fichier d'un autre "
            "match, ou date de l'export ?") in html
    assert 'id="fileDateApply"' not in html


def test_same_or_next_day_not_said():
    assert "date écrite dans" not in _import([("a.csv", "Date : 02/11/2025\n" + GOOD)], "2025-11-02")
    assert "date écrite dans" not in _import([("a.csv", "Date : 03/11/2025\n" + GOOD)], "2025-11-02")
    assert "date écrite dans" not in _import([("a.csv", GOOD)], "2025-11-02")
