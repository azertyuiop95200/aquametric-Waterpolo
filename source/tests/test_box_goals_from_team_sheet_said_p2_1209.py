"""P2-1209 : feuille par joueuse (6 – 3) + tableau d'équipes du même import (7 – 3 : un but sans joueuse). Le score 7 – 3
était dit « feuille de totaux importée (somme des lignes de joueuses / des buts des joueuses) » : faux. Il est attribué au
tableau d'équipes, avec la somme de la feuille rappelée ; sans tableau, phrase inchangée."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

SHEET = "Equipe;Numero;Nom;Buts;Tirs;Arrets\n{t};3;Ana;4;8;\n{t};5;Bea;2;5;\n{t};1;Zoe;0;0;9\nSète;7;Cy;3;9;\nSète;1;Lou;0;0;6\n"


def _pages(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21209-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    txt = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))
    return txt(client.get(f"/matches/{mid}/analysis/report.html").text), txt(client.get(f"/matches/{mid}/analysis/result").text)


def test_score_completed_by_team_sheet_is_attributed_to_it():
    report, page = _pages([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;7;3\nTirs;14;9\n")])
    assert ("Score final 7 – 3 : celui du tableau de totaux par équipe importé, qui compte aussi des buts sans joueuse "
            "(feuille par joueuse : 6 – 3)") in report, report
    assert "somme des buts des joueuses" not in report
    assert "buts 7 – 3 (tableau d’équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : 6 – 3)" in report
    assert "7 – 3 tableau d’équipes importé (compte aussi des buts sans joueuse ; feuille par joueuse : 6 – 3)" in page
    assert "buts 7 – 3 (tableau d’équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : 6 – 3)" in page


def test_player_sheet_alone_unchanged():
    report, page = _pages([("feuille.csv", SHEET)])
    assert "Score final 6 – 3 : celui de la feuille de totaux importée (somme des buts des joueuses, sans chronologie)" in report
    assert "6 – 3 feuille de totaux importée (somme des lignes de joueuses)" in page
    assert "buts sans joueuse" not in report + page
