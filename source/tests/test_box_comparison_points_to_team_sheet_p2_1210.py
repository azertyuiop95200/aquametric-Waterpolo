"""P2-1210 : feuille par joueuse + tableau d'équipes : le comparatif (feuille, 6 – 3) sous un en-tête 7 – 3 ne disait pas
qu'un tableau d'équipes était aussi importé ni où le lire."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

SHEET = "Equipe;Numero;Nom;Buts;Tirs\n{t};3;Ana;4;8\n{t};5;Bea;2;5\nSète;7;Cy;3;9\n"


def _stats(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21210-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{int(r.headers['location'].split('/')[2])}/statistiques").text
    return team, html, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'")


def test_comparison_points_to_team_sheet_with_more_goals():
    team, html, t = _stats([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;7;3\nExclusions;5;6\n")])
    assert 'id="cmpFeuilleTableau"' in html and 'href="#tableauEquipes"' in html and 'id="tableauEquipes"' in html
    assert (f"Un tableau de totaux par équipe est aussi importé (buts {team} 7 – 3 Sète, il compte des buts absents des "
            "lignes de joueuses)") in t, t


def test_no_note_without_team_sheet():
    _, html, _ = _stats([("feuille.csv", SHEET)])
    assert 'id="cmpFeuille"' in html and 'id="cmpFeuilleTableau"' not in html
