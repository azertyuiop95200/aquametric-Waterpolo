"""P3-2751 (sonde 715 : `sonde_deux_fichiers.py --trois --dater --lille-goal-unfilmed --feuilles mt-ecart --tableaux ecart
--xlsx classeur-equipes --duree 7:00`) : codage P1–P3 (2 – 1), feuilles par joueuse de MI-TEMPS 3 – 1 et tableau d'équipes
par QUART au même score (P4 0 – 0). L'en-tête disait seulement « Score final 3 – 1 (feuille par joueuse importée et tableau
d'équipes importé, même score), sans chronologie : les périodes non codées n'y sont pas détaillées » : la feuille de MT2
(P3 codée + P4 non codée) ne sépare pas P4, mais le tableau d'équipes, au même score, donne P4 0 – 0 — l'écart avec le
score codé ne vient donc pas de P4. Rien n'est compté ni corrigé."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

EV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,4,tir,but\n2,4:50,A,7,tir,but\n3,6:30,B,9,tir,but\n"
MT = {1: "Equipe;Bonnet;Buts;Tirs\nGranville;4;2;3\nGranville;7;1;2\nLille;9;1;1\n",
      2: "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;0\nGranville;7;0;0\nLille;9;0;0\n"}
Q = {1: (2, 0), 2: (1, 1), 3: (0, 0), 4: (0, 0)}


def _text(html):
    html = re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'").replace("&#39;", "'").replace("’", "'")


def _pages(q=None):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p32751-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("ev.csv", EV.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"}, follow_redirects=False,
                    files=[("files", (f"MT{h}.csv", MT[h].encode(), "text/csv")) for h in (1, 2)])
    assert r.status_code == 303, r.text
    q = q or Q
    r = client.post(f"/matches/{mid}/codage/import", follow_redirects=False,
                    data={"mode": "ajouter", "periodes_fichiers": [f"equipes_q{k}.csv={k}" for k in q]},
                    files=[("files", (f"equipes_q{k}.csv", f"Statistique;Granville;Lille\nButs;{a};{b}\n".encode(), "text/csv"))
                           for k, (a, b) in q.items()])
    assert r.status_code == 303, r.text
    return [_text(client.get(u).text) for u in (f"/matches/{mid}/statistiques", f"/matches/{mid}/analysis/report.html")]


def test_gap_checked_with_team_sheet_quarters():
    for t in _pages():
        assert "Score final 3 – 1 (feuille par joueuse importée et tableau d'équipes importé, même score" in t, t[:5000]
        assert ("écart avec le score codé (2 – 1) non expliqué par les périodes non codées (tableau d'équipes de P4 : 0 – 0)"
                in t), t[:5000]


def test_gap_explained_by_team_sheet_quarter():
    # Tableau d'équipes P1 1 – 0, P2 1 – 1, P3 0 – 0, P4 1 – 0 (3 – 1, même score que la feuille) : P4 fait tout l'écart.
    for t in _pages({1: (1, 0), 2: (1, 1), 3: (0, 0), 4: (1, 0)}):
        assert ("buts des périodes non codées d'après le tableau d'équipes importé : P4 1 – 0 (sans chronologie) ; avec le "
                "score codé (2 – 1), ils font exactement ce score final") in t, t[:5000]
        assert "non expliqué" not in t
