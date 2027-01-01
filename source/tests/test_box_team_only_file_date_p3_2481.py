"""P3-2481 : date du match écrite dans une feuille de totaux par joueuse ou un tableau d'équipes importés SEULS (sans
actions) : ces chemins d'import à part ne la lisaient pas (P3-2471 : seulement avec un fichier d'actions) — règles actuelles
supposées sans un mot pour un match d'avant juillet 2025."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

NOTE = "date écrite dans « {} » : 12/10/2024, antérieure à juillet 2025 — non appliquée"


def _page(files, match_date=""):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2481-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", (n, x.encode(), "text/csv")) for n, x in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice", "match_date": match_date})
    assert r.status_code == 200, r.text
    return re.sub(r"\s+", " ", r.text).replace("&#x27;", "'")


def test_box_score_alone_date_said():
    html = _page([("Rouen.csv", "Date : 12/10/2024\nbonnet,nom,buts,tirs\n3,Alice,2,4\n5,Léa,1,3\n"),
                  ("Nice.csv", "bonnet,nom,buts,tirs\n4,Rivale,1,5\n")])
    assert NOTE.format("Rouen.csv") in html
    assert NOTE.format("Rouen.csv") not in _page([("Rouen.csv", "Date : 12/10/2024\nbonnet,nom,buts,tirs\n3,Alice,2,4\n")],
                                                 match_date="2024-10-12")


def test_team_sheet_alone_date_said():
    html = _page([("bilan.csv", "Date du match;12/10/2024;\nStatistique;Rouen;Nice\nButs;2;1\nTirs;14;9\n")])
    assert NOTE.format("bilan.csv") in html
    assert "date écrite dans" not in _page([("bilan.csv", "Date du match;12/10/2026;\nStatistique;Rouen;Nice\nButs;2;1\n")])
