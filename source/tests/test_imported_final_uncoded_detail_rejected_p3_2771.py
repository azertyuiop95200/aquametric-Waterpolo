"""P3-2771 (sonde 717 `sonde_deux_fichiers.py --sup-trou --code-lille 6:30 --feuilles ecart --tableaux ecart --xlsx classeur
--duree 7:00`) : codage partiel (P1, P2), un but rejeté à l'import (chrono invalide) qui fait tout l'écart avec le fichier.
L'en-tête disait « … il explique tout l'écart), sans chronologie : les périodes non codées n'y sont pas détaillées » alors que
le tableau d'équipes importé donne les buts de P3 et P4. → « …, sans chronologie ; buts des périodes non codées d'après le
tableau d'équipes importé : P3 1 – 0, P4 0 – 0 (sans chronologie). »"""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

EV = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,A,5,tir,arret\n1,5:00,B,7,tir,but\n"
      "2,7:00,A,3,tir,but\n{extra}")
TEAM = "Statistique;{t};Sète\nButs;4;1\nQ1;1;1\nQ2;2;0\nQ3;1;0\nQ4;0;0\n"


def _pages(extra):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p32771-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new",
                    files=[("files", ("bilan.csv", TEAM.format(t=team).encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "append"},
                    files=[("files", ("ev.csv", EV.format(extra=extra).encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    out = []
    for url in (f"/matches/{mid}/statistiques", f"/matches/{mid}/analysis/report.html"):
        html = re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", client.get(url).text)
        out.append(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'").replace("&#39;", "'").replace("’", "'"))
    return out, team


def test_rejected_goal_whole_gap_uncoded_periods_detailed():
    pages, team = _pages("2,9:30,A,4,tir,but\n")
    for t in pages:
        assert f"1 but de {team} rejeté à l'import, non compté (à recoder) — il explique tout l'écart" in t, t[:4000]
        assert ("sans chronologie ; buts des périodes non codées d'après le tableau d'équipes importé : P3 1 – 0, P4 0 – 0 "
                "(sans chronologie).") in t, t[:4000]
        assert "les périodes non codées n'y sont pas détaillées" not in t
        assert "font exactement ce score final" not in t


def test_without_rejected_goal_gap_unexplained_unchanged():
    pages, _ = _pages("")
    for t in pages:
        assert "non expliqué par les périodes non codées (tableau d'équipes de P3, P4 : 1 – 0)" in t, t[:4000]
        assert "buts des périodes non codées d'après" not in t
