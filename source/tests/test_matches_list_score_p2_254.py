"""P2-254 : « Vos matchs » et « Reprendre une analyse » ne donnaient jamais le résultat d'un match codé ou créé depuis
des fichiers de stats. Score codé affiché (mêmes règles que le bandeau du rapport : inconnu = « ? », jamais 0), rien
sans codage."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2254-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_lists_show_coded_score_in_team_order():
    client = _client()
    team = f"Equipe {uuid.uuid4().hex[:6]}"
    csv = ("periode;chrono;equipe;joueur;type;issue\n1;6:30;Home;5;tir;but\n1;5:10;Away;3;tir;but\n"
           "2;4:00;Away;3;tir;but\n4;1:00;Away;11;tir;but\n4;0:30;Home;2;tir;but\n3;3:00;Home;5;tir;arret\n")
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Rouen", "notre_equipe": "exterieur"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get("/matches").text
    assert "<th>Score codé</th>" in page
    row = page[page.index(f"<td>{team}</td>"):]
    row = row[:row.index("</tr>")]
    assert "3 – 2</span>" in row, row  # notre équipe (à l'extérieur) 3, Rouen 2 — pas inversé
    dash = client.get("/dashboard").text
    assert f"<b>{team} 3 – 2 Rouen</b>" in dash


def test_no_score_without_coding():
    client = _client()
    team = f"Equipe {uuid.uuid4().hex[:6]}"
    r = client.post("/analysis/url/create", data={"team_name": team, "opponent": "Rouen", "category": "Women",
                                                   "video_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"},
                    follow_redirects=False)
    assert r.status_code in (302, 303), r.text
    page = client.get("/matches").text
    row = page[page.index(f"<td>{team}</td>"):]
    row = row[:row.index("</tr>")]
    assert "–" not in row.split("</td>")[2] and "<td>—</td>" in row, row
    assert f"<b>{team} — Rouen</b>" in client.get("/dashboard").text
