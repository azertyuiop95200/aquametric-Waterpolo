"""P2-1202 : match dont la seule donnée est un tableau de totaux par équipe — « Couverture des 12 familles » disait
« Buts et score ○ Non mesuré » sous un en-tête « 11 – 9 » importé. Les familles données par le tableau sont « Partiel »
en nommant la source (totaux par équipe, sans chronologie) ; celles qu'il ne donne pas restent « Non mesuré »."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).replace("&#x27;", "'")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21202-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _coverage(client, team, files):
    r = client.post("/stats/import/new", files=[("files", (n, c.encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{mid}/statistiques").text
    sec = html[html.index('<section id="couverture">'):]
    return _text(sec[:sec.index("</section>")])


def test_team_sheet_alone_marks_its_families_partial():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    t = _coverage(client, team, [("bilan.csv", f"Statistique;Sète;{team}\nButs;9;11\nTirs;25;30\nArrêts;9;6\n")])
    assert re.search(r"Buts et score ◐ Partiel Tableau d'équipes importé : buts par équipe", t), t
    assert re.search(r"Tirs, cadrage, conversion ◐ Partiel Tableau d'équipes importé : tirs par équipe", t), t
    assert re.search(r"Gardiennes, arrêts, relances ◐ Partiel Tableau d'équipes importé : arrêts gardienne par équipe", t), t
    assert re.search(r"Passes, réussite, réseau ○ Non mesuré", t), t  # absent du tableau : jamais inventé


def test_coding_families_unchanged():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    coded = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n2,6:00,B,4,tir,arrete\n"
    t = _coverage(client, team, [("m.csv", coded), ("bilan.csv", f"Statistique;{team};Sète\nButs;1;0\nTirs;3;4\nPasses décisives;1;0\n")])
    assert re.search(r"Buts et score ● Mesuré", t), t  # mesuré par le codage : pas remplacé par le tableau
    assert "Buts et score ◐ Partiel Tableau" not in t


def test_with_team_sheet_pure():
    from analytics.advanced import with_team_sheet
    rows = [dict(famille="Buts et score", statut="Non mesuré", prerequis="Tirs avec issue « but »"),
            dict(famille="Temps de jeu, rotations", statut="Non mesuré", prerequis="x")]
    assert with_team_sheet(rows, None) == rows
    out = with_team_sheet(rows, {"A": {"buts": 3}, "B": {"buts": 2}})
    assert out[0]["statut"] == "Partiel" and "codage action par action" in out[0]["prerequis"]
    assert out[1]["statut"] == "Non mesuré"
