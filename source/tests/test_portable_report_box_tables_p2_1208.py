"""P2-1208 : rapport exporté (HTML / .zip) d'un match à feuille de totaux par joueuse : seulement « 5 joueuses, buts 6 – 3 ».
Totaux par équipe et lignes des joueuses tels qu'importés (« – » = absent, jamais zéro)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_portable_report_lists_team_totals_and_players():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21208-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    sheet = (f"Equipe;Numero;Nom;Buts;Tirs;Arrets;Buts encaisses;Exclusions\n{team};3;Ana;4;8;;;1\n{team};5;Bea;2;5;;;2\n"
             f"{team};1;Zoe;0;0;9;3;\nSète;7;Cy;3;9;;;1\nSète;1;Lou;0;0;6;6;\n")
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{mid}/analysis/report.html").text
    assert 'id="boxScoreTeams"' in html and 'id="boxScorePlayers"' in html
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "Buts 6 3 Tirs 13 9" in t, t
    assert "Exclusions commises 3 1" in t
    assert "Arrêts % 75 % 50 %" in t  # 9 / (9 + 3), 6 / (6 + 6)
    assert f"{team} #3 Ana 4 8 1 – – " in t  # arrêts / buts encaissés absents : « – », jamais 0
    assert "Sète #1 Lou 0 0 – 6 6 " in t, t
