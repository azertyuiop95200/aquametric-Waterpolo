"""P2-2710 (sonde 711) : codage partiel (P1, P2) + tableau d'équipes du match entier qui détaille chaque période : l'en-tête
disait « Score final 3 – 1 (tableau d'équipes importé), sans chronologie : les périodes non codées n'y sont pas détaillées »
alors que le tableau donne P3 1 – 0, P4 0 – 0 et que, ajoutés au score codé (2 – 1), ils font exactement ce score final."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

EV = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,A,5,tir,arret\n1,5:00,B,7,tir,but\n2,7:00,A,3,tir,but\n"
TEAM = "Statistique;{t};Sète\nButs;{a};1\nQ1;1;1\nQ2;1;0\nQ3;{q3};0\nQ4;0;0\n"


def _pages(a=3, q3=1):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p22710-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new",
                    files=[("files", ("bilan.csv", TEAM.format(t=team, a=a, q3=q3).encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "append"},
                    files=[("files", ("ev.csv", EV.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    out = []
    for url in (f"/matches/{mid}/statistiques", f"/matches/{mid}/analysis/report.html"):
        html = re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", client.get(url).text)
        out.append(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'").replace("&#39;", "'").replace("’", "'"))
    return out


def test_uncoded_periods_of_team_sheet_explain_final_score():
    for t in _pages():
        assert ("Score final 3 – 1 (tableau d'équipes importé), sans chronologie ; buts des périodes non codées d'après le "
                "tableau d'équipes importé : P3 1 – 0, P4 0 – 0 (sans chronologie) ; avec le score codé (2 – 1), ils font "
                "exactement ce score final.") in t, t[:4000]
        assert "les périodes non codées n'y sont pas détaillées" not in t


def test_unexplained_gap_keeps_previous_wording():
    # Tableau 4 – 1 mais P3 1 – 0, P4 0 – 0 : écart non expliqué → pas de « font exactement », réserve existante gardée.
    for t in _pages(a=4):
        assert "font exactement ce score final" not in t
        assert "Score final 4 – 1" in t
        # La réserve cite déjà les buts du tableau dans les périodes non codées : plus « n'y sont pas détaillées ».
        assert "non expliqué par les périodes non codées (tableau d'équipes de P3, P4 : 1 – 0)" in t, t[:4000]
        assert "les périodes non codées n'y sont pas détaillées" not in t
